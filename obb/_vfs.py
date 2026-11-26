"""In-memory Virtual File System (VFS) and bot lifecycle registry for protected market bundles."""

from __future__ import annotations

import copy
from pathlib import Path, PurePosixPath
import threading
from typing import Any, Optional

VIRTUAL_ROOT = "__obb_bundle__"

_LOCK = threading.RLock()
_ACTIVE = False
_FILES: dict[str, bytes] = {}
_LOWER_MAP: dict[str, str] = {}
_CONFIG_DATA: dict[str, Any] = {}
_ACTIVE_BOTS: list[Any] = []


def _clear_screen_image_cache() -> None:
    try:
        from . import screen
        if hasattr(screen, "_IMAGE_CACHE") and isinstance(screen._IMAGE_CACHE, dict):
            screen._IMAGE_CACHE.clear()
    except Exception:
        pass


def activate(files: dict[str, bytes], config_data: Optional[dict[str, Any]] = None) -> None:
    """Activates the in-memory bundle asset store for protected execution."""
    global _ACTIVE, _FILES, _LOWER_MAP, _CONFIG_DATA
    normalized: dict[str, bytes] = {}
    lower_map: dict[str, str] = {}
    for raw_k, val in (files or {}).items():
        clean_k = PurePosixPath(str(raw_k).replace("\\", "/").lstrip("./")).as_posix()
        if not clean_k or clean_k == ".":
            continue
        normalized[clean_k] = bytes(val)
        lower_map[clean_k.lower()] = clean_k
    with _LOCK:
        _FILES = normalized
        _LOWER_MAP = lower_map
        _CONFIG_DATA = copy.deepcopy(config_data) if isinstance(config_data, dict) else {}
        _ACTIVE = True
        _clear_screen_image_cache()


def deactivate() -> None:
    """Clears all virtual bundle files from memory."""
    global _ACTIVE, _FILES, _LOWER_MAP, _CONFIG_DATA
    with _LOCK:
        _ACTIVE = False
        _FILES = {}
        _LOWER_MAP = {}
        _CONFIG_DATA = {}
        _clear_screen_image_cache()


def is_active() -> bool:
    with _LOCK:
        return _ACTIVE


def normalize_key(path: str | Path) -> str:
    """Extracts archive-relative POSIX path from virtual or relative path."""
    s = str(path).replace("\\", "/").strip()
    marker = f"{VIRTUAL_ROOT}/"
    if marker in s:
        s = s.rsplit(marker, 1)[-1]
    elif s == VIRTUAL_ROOT:
        return ""
    else:
        # Handle Path objects constructed relative to cwd when cwd contains VIRTUAL_ROOT or project root
        try:
            cwd_str = Path.cwd().as_posix().rstrip("/")
            if s.lower().startswith((cwd_str + "/").lower()):
                s = s[len(cwd_str) + 1 :]
        except Exception:
            pass
    while s.startswith("./"):
        s = s[2:]
    s = s.lstrip("/")
    # Resolve any redundant '.' or '..' safely inside POSIX path if possible
    parts: list[str] = []
    for part in s.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


def resolve_archive_key(path: str | Path) -> Optional[str]:
    """Returns canonical key present in VFS or None if path does not belong to VFS."""
    key = normalize_key(path)
    if not key:
        return None
    with _LOCK:
        if not _ACTIVE:
            return None
        if key in _FILES:
            return key
        return _LOWER_MAP.get(key.lower())


def has_asset(path: str | Path) -> bool:
    return resolve_archive_key(path) is not None


def get_asset_bytes(path: str | Path) -> Optional[bytes]:
    key = resolve_archive_key(path)
    if not key:
        return None
    with _LOCK:
        return _FILES.get(key)


def get_ram_config() -> dict[str, Any]:
    with _LOCK:
        return copy.deepcopy(_CONFIG_DATA)


def set_ram_config(config_data: dict[str, Any]) -> None:
    global _CONFIG_DATA
    with _LOCK:
        _CONFIG_DATA = copy.deepcopy(config_data) if isinstance(config_data, dict) else {}


def register_active_bot(bot: Any) -> None:
    with _LOCK:
        if bot not in _ACTIVE_BOTS:
            _ACTIVE_BOTS.append(bot)


def unregister_active_bot(bot: Any) -> None:
    with _LOCK:
        if bot in _ACTIVE_BOTS:
            _ACTIVE_BOTS.remove(bot)


def stop_active_bots() -> None:
    with _LOCK:
        bots = list(_ACTIVE_BOTS)
    for b in bots:
        try:
            if hasattr(b, "stop") and callable(b.stop):
                b.stop()
        except Exception:
            pass
