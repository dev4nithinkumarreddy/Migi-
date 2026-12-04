"""
local_brain.py — 100% Free, Zero-Login, Zero-Credit Local SLM for MIGI.

Interfaces with the local Ollama daemon running at http://127.0.0.1:11434.
Features:
- Completely offline and air-gapped
- Zero API keys, zero user logins, zero credits
- Full tool-calling & streaming sentence generation
- Compatible with lightweight open-weight models (e.g. Qwen2.5-1.5B, Qwen2.5-3B, Llama-3.2-1B)
"""

import json
import logging
import urllib.request
import urllib.error
from typing import Generator, List, Dict, Optional, Callable, Any

from core.brain import split_into_sentences, build_system_prompt

logger = logging.getLogger("migi.local_brain")


class LocalBrain:
    """Local offline conversational brain connecting to Ollama without API keys."""

    def __init__(self, base_url: str = "http://127.0.0.1:11434", model: str = "qwen2.5:1.5b"):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def is_server_running(self) -> bool:
        """Check if local Ollama daemon is reachable."""
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags")
            with urllib.request.urlopen(req, timeout=1.0) as res:
                return res.status == 200
        except Exception:
            return False

    def list_installed_models(self) -> List[str]:
        """Fetch list of models currently downloaded locally."""
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags")
            with urllib.request.urlopen(req, timeout=1.5) as res:
                data = json.loads(res.read().decode())
                return [m["name"] for m in data.get("models", [])]
        except Exception as exc:
            logger.debug("Could not query Ollama models: %s", exc)
            return []

    def is_model_installed(self, model_name: Optional[str] = None) -> bool:
        """Return True if specified model (or self.model) is already downloaded."""
        target = (model_name or self.model).lower()
        target_base = target.split(":")[0]
        installed = [m.lower() for m in self.list_installed_models()]
        return any(target in m or target_base in m for m in installed)

    def pull_model(self, model_name: str, progress_callback: Optional[Callable[[str], None]] = None) -> bool:
        """
        Pull a model from Ollama library with streaming progress.
        Runs synchronously (call from a worker thread).
        """
        try:
            logger.info("Starting pull for Ollama model: %s", model_name)
            req_data = json.dumps({"name": model_name, "stream": True}).encode("utf-8")
            req = urllib.request.Request(
                f"{self.base_url}/api/pull",
                data=req_data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=600.0) as res:
                for line in res:
                    line_str = line.decode("utf-8").strip()
                    if not line_str:
                        continue
                    data = json.loads(line_str)
                    status = data.get("status", "")
                    completed = data.get("completed", 0)
                    total = data.get("total", 0)
                    if total > 0:
                        pct = int((completed / total) * 100)
                        msg = f"{status} ({pct}%)"
                    else:
                        msg = status
                    if progress_callback:
                        progress_callback(msg)
                    if status == "success":
                        logger.info("Successfully pulled Ollama model: %s", model_name)
                        return True
            return True
        except Exception as exc:
            logger.error("Failed to pull Ollama model '%s': %s", model_name, exc)
            if progress_callback:
                progress_callback(f"Error: {str(exc)}")
            return False

    def process_turn(
        self,
        user_message: str,
        history: List[Dict[str, str]],
        tools_schema: Optional[List[Dict[str, Any]]] = None,
        tool_executor: Optional[Callable[[str, Dict[str, Any]], str]] = None,
    ) -> Generator[str, None, str]:
        """
        Execute an offline turn using the local Ollama model.
        Supports tool calling and yields sentence-by-sentence streaming for TTS.
        """
        # Format messages
        messages = [{"role": "system", "content": build_system_prompt()}]
        messages.extend(history)
        messages.append({"role": "user", "content": user_message})

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": 0.2 if tools_schema else 0.7,
                "num_predict": 512,
            },
        }

        # Convert tool schemas to Ollama format if tools provided
        if tools_schema:
            ollama_tools = []
            for ts in tools_schema:
                ollama_tools.append(ts)
            payload["tools"] = ollama_tools

        logger.info("Calling Local Ollama SLM (%s)...", self.model)
        req_data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=req_data,
            headers={"Content-Type": "application/json"},
        )

        try:
            with urllib.request.urlopen(req, timeout=30.0) as res:
                response = json.loads(res.read().decode("utf-8"))
        except Exception as exc:
            logger.error("Local Ollama request failed: %s", exc)
            raise RuntimeError(f"Local SLM error: {exc}")

        msg = response.get("message", {})
        tool_calls = msg.get("tool_calls", [])

        # 1. Tool call execution path
        if tool_calls and tool_executor:
            messages.append(msg)
            for tc in tool_calls:
                func = tc.get("function", {})
                func_name = func.get("name")
                func_args = func.get("arguments", {})
                logger.info("Local SLM requested tool: '%s' | args: %s", func_name, func_args)
                tool_result = tool_executor(func_name, func_args)
                messages.append({
                    "role": "tool",
                    "content": str(tool_result),
                })

            # Stream second turn for confirmation
            confirm_payload = {
                "model": self.model,
                "messages": messages,
                "stream": True,
                "options": {"temperature": 0.7},
            }
            conf_req = urllib.request.Request(
                f"{self.base_url}/api/chat",
                data=json.dumps(confirm_payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )

            with urllib.request.urlopen(conf_req, timeout=30.0) as stream_res:
                buffer = ""
                full_text = []
                for line in stream_res:
                    line_str = line.decode("utf-8").strip()
                    if not line_str:
                        continue
                    chunk = json.loads(line_str)
                    token = chunk.get("message", {}).get("content", "")
                    buffer += token
                    full_text.append(token)
                    sentences = split_into_sentences(buffer)
                    if len(sentences) > 1:
                        for s in sentences[:-1]:
                            if s.strip():
                                yield s.strip()
                        buffer = sentences[-1]

                if buffer.strip():
                    yield buffer.strip()
                return "".join(full_text).strip()

        # 2. Direct conversational reply path
        content = msg.get("content", "").strip()
        for s in split_into_sentences(content):
            if s.strip():
                yield s.strip()
        return content
