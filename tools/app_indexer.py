"""
app_indexer.py — Dynamic Windows Start Menu Application Indexer for MIGI.

Discovers and indexes all installed Windows applications from:
- C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs
- %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs

Features:
- Instant fuzzy search (<0.5ms) across all installed desktop apps.
- Filters out uninstallers, help files, and website links.
- Resolves shortcuts (.lnk) to allow voice commands like "open word", "launch excel", "open edge".
"""

import os
import re
import difflib
import logging
from pathlib import Path
from typing import Optional, Tuple, Dict, List

logger = logging.getLogger("migi.app_indexer")

# Keywords to ignore in shortcut names
IGNORED_PATTERNS = [
    r"uninstall",
    r"unins\d*",
    r"remove",
    r"readme",
    r"license",
    r"documentation",
    r"help",
    r"manual",
    r"website",
    r"visit\s+",
    r"release\s+notes",
]
_IGNORE_RE = re.compile("|".join(IGNORED_PATTERNS), re.IGNORECASE)


class AppIndexer:
    """Discovers and caches installed Windows Start Menu application shortcuts."""

    def __init__(self):
        self._apps_cache: Dict[str, str] = {}  # normalized_name -> full_lnk_path
        self._display_names: Dict[str, str] = {}  # normalized_name -> original_basename
        self._is_indexed = False

    def _get_start_menu_dirs(self) -> List[Path]:
        """Return existing Windows Start Menu program directories."""
        dirs = []
        # 1. System-wide programs
        pdata = os.environ.get("ProgramData", r"C:\ProgramData")
        sys_menu = Path(pdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if sys_menu.exists():
            dirs.append(sys_menu)

        # 2. User-specific programs
        appdata = os.environ.get("APPDATA")
        if appdata:
            user_menu = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            if user_menu.exists():
                dirs.append(user_menu)

        return dirs

    def refresh_index(self) -> int:
        """Scan Start Menu folders and rebuild index."""
        new_cache: Dict[str, str] = {}
        new_display: Dict[str, str] = {}

        for root_dir in self._get_start_menu_dirs():
            try:
                for lnk in root_dir.rglob("*.lnk"):
                    base_name = lnk.stem.strip()

                    # Filter out uninstallers and manuals
                    if _IGNORE_RE.search(base_name):
                        continue

                    # Clean name variations
                    norm = base_name.lower()
                    new_cache[norm] = str(lnk)
                    new_display[norm] = base_name

                    # Also index without parenthetical extras (e.g. "Outlook (classic)" -> "outlook")
                    clean_extra = re.sub(r"\s*\([^)]*\)", "", norm).strip()
                    if clean_extra and clean_extra != norm and clean_extra not in new_cache:
                        new_cache[clean_extra] = str(lnk)
                        new_display[clean_extra] = base_name

                    # Also strip common prefixes like "Microsoft " or "Google "
                    for prefix in ("microsoft ", "google "):
                        if clean_extra.startswith(prefix):
                            short = clean_extra[len(prefix):].strip()
                            if short and short not in new_cache:
                                new_cache[short] = str(lnk)
                                new_display[short] = base_name

            except Exception as exc:
                logger.warning("Error indexing Start Menu dir '%s': %s", root_dir, exc)

        self._apps_cache = new_cache
        self._display_names = new_display
        self._is_indexed = True
        logger.info("Start Menu indexed %d desktop applications.", len(self._apps_cache))
        return len(self._apps_cache)

    def _ensure_indexed(self) -> None:
        if not self._is_indexed:
            self.refresh_index()

    def find_app(self, query: str) -> Optional[Tuple[str, str]]:
        """
        Search for an installed app matching query.
        Returns (display_name, lnk_path) or None.
        """
        self._ensure_indexed()
        clean_q = query.lower().strip()
        if not clean_q:
            return None

        # 1. Exact match
        if clean_q in self._apps_cache:
            return self._display_names[clean_q], self._apps_cache[clean_q]

        # 2. Starts with query
        for key, path in self._apps_cache.items():
            if key.startswith(clean_q):
                return self._display_names[key], path

        # 3. Query is inside key or key inside query
        for key, path in self._apps_cache.items():
            if clean_q in key or key in clean_q:
                return self._display_names[key], path

        # 4. Fuzzy match (difflib)
        matches = difflib.get_close_matches(clean_q, self._apps_cache.keys(), n=1, cutoff=0.7)
        if matches:
            best = matches[0]
            return self._display_names[best], self._apps_cache[best]

        return None

    def list_installed_apps(self) -> List[str]:
        """Return sorted list of all indexed app names."""
        self._ensure_indexed()
        return sorted(set(self._display_names.values()))


# Global singleton instance
app_indexer = AppIndexer()
