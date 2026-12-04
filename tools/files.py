"""
files.py — Sandboxed file operations for Migi restricted to allowed_root.
"""

import os
from pathlib import Path
from typing import Optional, Dict, Any
from tools.registry import registry

DEFAULT_ALLOWED_ROOT = Path("C:/Users/chitt/Documents/Migi").resolve()


def _get_allowed_root(context: Optional[Dict[str, Any]] = None) -> Path:
    """Retrieve allowed root from context/config or fallback to default."""
    if context and "config" in context:
        root_str = context["config"].get("paths", {}).get("allowed_root")
        if root_str:
            root = Path(os.path.expanduser(root_str)).resolve()
            root.mkdir(parents=True, exist_ok=True)
            return root
    DEFAULT_ALLOWED_ROOT.mkdir(parents=True, exist_ok=True)
    return DEFAULT_ALLOWED_ROOT


def _resolve_safe_path(rel_path: str, context: Optional[Dict[str, Any]] = None) -> Path:
    """
    Resolve and validate that rel_path is strictly inside the allowed root.
    Blocks '..', symlinks, drive letters, UNC paths, alternate data streams,
    reserved device names, and trailing dots/spaces.
    An empty path or '.' resolves directly to the sandbox root.
    """
    root = _get_allowed_root(context)
    if not rel_path or not str(rel_path).strip() or str(rel_path).strip() in (".", "./", ".\\"):
        return root

    raw_str = str(rel_path)
    if raw_str.endswith(" ") or (raw_str.endswith(".") and raw_str not in (".", "..")):
        raise PermissionError(f"Access denied: Trailing spaces or dots are not permitted: '{rel_path}'")

    clean_str = raw_str.strip()

    # Reject UNC paths
    if clean_str.startswith(("\\\\", "//")):
        raise PermissionError(f"Access denied: UNC paths not permitted: '{rel_path}'")

    # Reject drive letters and alternate data streams (colons)
    if ":" in clean_str:
        raise PermissionError(f"Access denied: Colons, drive letters, and alternate data streams not permitted: '{rel_path}'")

    # Reject Windows reserved device names and trailing dots/spaces in any component
    reserved = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}
    parts = clean_str.replace("\\", "/").split("/")
    for p in parts:
        if not p:
            continue
        if p.endswith(" ") or (p.endswith(".") and p not in (".", "..")):
            raise PermissionError(f"Access denied: Trailing spaces or dots are not permitted in component '{p}'.")
        base = p.split(".")[0].lower()
        if base in reserved:
            raise PermissionError(f"Access denied: Windows reserved device name '{p}' is not allowed.")

    clean_rel = clean_str.lstrip("/\\")

    # Combine and resolve canonical path
    target = (root / clean_rel).resolve()

    # Verify that root is a parent of target or target is root
    try:
        target.relative_to(root)
    except ValueError:
        raise PermissionError(f"Access denied: Path '{rel_path}' is outside allowed folder '{root}'.")

    return target


def create_folder(folder_name: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Create a new folder inside the allowed directory."""
    if not folder_name or not folder_name.strip():
        return "Error: Folder name cannot be empty."
    try:
        target = _resolve_safe_path(folder_name, context)
        if target.exists():
            return f"Folder '{target.name}' already exists."
        target.mkdir(parents=True, exist_ok=True)
        return f"Done, created folder '{target.name}'."
    except PermissionError as pe:
        return str(pe)
    except Exception as exc:
        return f"Failed to create folder: {str(exc)}"


def create_file(file_name: str, content: str = "", context: Optional[Dict[str, Any]] = None) -> str:
    """Create a new file with content. Requires confirmation if overwriting an existing file."""
    if not file_name or not file_name.strip():
        return "Error: File name cannot be empty."
    try:
        target = _resolve_safe_path(file_name, context)

        # Check if file already exists
        if target.exists():
            confirm = context.get("confirm_callback") if context else None
            if confirm:
                confirmed = confirm(f"overwrite existing file '{target.name}'")
                if not confirmed:
                    return f"Cancelled: Overwriting '{target.name}' was declined."
            else:
                return f"File '{target.name}' already exists. Overwrite requires confirmation."

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Done, created file '{target.name}' ({len(content)} characters)."
    except PermissionError as pe:
        return str(pe)
    except Exception as exc:
        return f"Failed to create file: {str(exc)}"


def read_file(file_name: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Read and return content of a file."""
    if not file_name or not file_name.strip():
        return "Error: File name cannot be empty."
    try:
        target = _resolve_safe_path(file_name, context)
        if not target.exists() or not target.is_file():
            return f"File '{target.name}' not found."

        text = target.read_text(encoding="utf-8")
        # Truncate for spoken suitability if very long
        if len(text) > 2000:
            preview = text[:2000] + "... [truncated]"
            return f"Content of '{target.name}':\n{preview}"
        return f"Content of '{target.name}':\n{text}"
    except PermissionError as pe:
        return str(pe)
    except Exception as exc:
        return f"Failed to read file: {str(exc)}"


def append_to_file(file_name: str, content: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Append text content to a file."""
    if not file_name or not file_name.strip():
        return "Error: File name cannot be empty."
    try:
        target = _resolve_safe_path(file_name, context)
        target.parent.mkdir(parents=True, exist_ok=True)

        existing = target.read_text(encoding="utf-8") if target.exists() else ""
        separator = "\n" if existing and not existing.endswith("\n") else ""
        new_content = existing + separator + content

        target.write_text(new_content, encoding="utf-8")
        return f"Done, appended to '{target.name}'."
    except PermissionError as pe:
        return str(pe)
    except Exception as exc:
        return f"Failed to append to file: {str(exc)}"


def list_folder(folder_name: str = "", context: Optional[Dict[str, Any]] = None) -> str:
    """List files and folders inside a directory."""
    try:
        target = _resolve_safe_path(folder_name, context)
        if not target.exists():
            return f"Directory '{target.name}' does not exist."
        if not target.is_dir():
            return f"'{target.name}' is a file, not a directory."

        items = list(target.iterdir())
        if not items:
            return f"Folder '{target.name}' is empty."

        item_names = [f"{item.name}/" if item.is_dir() else item.name for item in items]
        return f"Contents of '{target.name}': " + ", ".join(item_names)
    except PermissionError as pe:
        return str(pe)
    except Exception as exc:
        return f"Failed to list folder: {str(exc)}"


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="create_folder",
    description="Create a new folder in the user's allowlisted Migi directory.",
    parameters={
        "type": "object",
        "properties": {
            "folder_name": {"type": "string", "description": "The name or relative path of the folder to create."}
        },
        "required": ["folder_name"],
    },
    func=create_folder,
)

registry.register(
    name="create_file",
    description="Create a new text file with content in the user's allowlisted Migi directory. Confirms before overwriting.",
    parameters={
        "type": "object",
        "properties": {
            "file_name": {"type": "string", "description": "The name of the file (e.g. 'ideas.txt')."},
            "content": {"type": "string", "description": "The text content to write into the file."},
        },
        "required": ["file_name"],
    },
    func=create_file,
)

registry.register(
    name="read_file",
    description="Read the text content of a file in the user's allowlisted Migi directory.",
    parameters={
        "type": "object",
        "properties": {
            "file_name": {"type": "string", "description": "The name or path of the file to read."}
        },
        "required": ["file_name"],
    },
    func=read_file,
)

registry.register(
    name="append_to_file",
    description="Append text content to an existing file in the user's allowlisted Migi directory.",
    parameters={
        "type": "object",
        "properties": {
            "file_name": {"type": "string", "description": "The name of the file."},
            "content": {"type": "string", "description": "The text to append."},
        },
        "required": ["file_name", "content"],
    },
    func=append_to_file,
)

registry.register(
    name="list_folder",
    description="List all files and subdirectories inside a folder in the allowlisted Migi directory.",
    parameters={
        "type": "object",
        "properties": {
            "folder_name": {"type": "string", "description": "Relative folder path, or leave empty for root.", "default": ""}
        },
        "required": [],
    },
    func=list_folder,
)
