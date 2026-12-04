"""
registry.py — Central registry for Migi tools with JSON schemas and execution dispatch.
"""

import json
import logging
from typing import Callable, Dict, Any, List, Optional

logger = logging.getLogger("migi.tools")


class Tool:
    """Represents an executable tool with metadata and JSON schema."""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        func: Callable[..., Any],
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.func = func

    def to_groq_schema(self) -> Dict[str, Any]:
        """Convert to OpenAI / Groq tool schema format, ensuring non-required fields allow null."""
        import copy
        sanitized_params = copy.deepcopy(self.parameters)
        req = set(sanitized_params.get("required", []))
        for prop_name, prop_def in sanitized_params.get("properties", {}).items():
            if prop_name not in req:
                t = prop_def.get("type")
                if isinstance(t, str) and t != "null":
                    prop_def["type"] = [t, "null"]
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": sanitized_params,
            },
        }


class ToolRegistry:
    """Stores and dispatches LLM tools."""

    def __init__(self):
        self._tools: Dict[str, Tool] = {}

    def register(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        func: Callable[..., Any],
    ) -> None:
        """Register a tool function."""
        tool = Tool(name, description, parameters, func)
        self._tools[name] = tool
        logger.debug("Registered tool: %s", name)

    def get_tool(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def get_schemas(self, names: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Return list of tool schemas for Groq API, optionally filtered by name."""
        if names:
            return [self._tools[n].to_groq_schema() for n in names if n in self._tools]
        return [tool.to_groq_schema() for tool in self._tools.values()]

    def execute(self, name: str, arguments: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> str:
        """
        Execute tool by name with arguments and optional context (e.g. confirmation callback).
        Returns a plain string or JSON string result.
        """
        tool = self._tools.get(name)
        if not tool:
            err = f"Error: Tool '{name}' not found."
            logger.error(err)
            return err

        context = context or {}
        try:
            logger.info("Executing tool '%s' with args: %s", name, arguments)
            # Inspect tool function to pass context if it accepts it
            import inspect
            sig = inspect.signature(tool.func)
            kwargs = dict(arguments)
            if "context" in sig.parameters:
                kwargs["context"] = context

            result = tool.func(**kwargs)
            if not isinstance(result, str):
                result = json.dumps(result, ensure_ascii=False)
            logger.info("Tool '%s' result: %s", name, result[:200])
            return result
        except Exception as exc:
            err_msg = f"Error executing tool '{name}': {str(exc)}"
            logger.error(err_msg, exc_info=True)
            return err_msg


# Global default registry instance
registry = ToolRegistry()
