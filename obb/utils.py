import logging
import random
import sys
import threading
import time


def clamp(val: float, min_val: float, max_val: float) -> int | float:
    """Clamps a number between min_val and max_val."""
    return max(min_val, min(val, max_val))


class CallableLogger:
    """Обертка над Logger, позволяющая вызывать log("сообщение") напрямую как log.info()."""

    def __init__(self, logger: logging.Logger):
        self._logger = logger

    def __call__(self, msg, *args, **kwargs):
        self._logger.info(msg, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._logger, name)


def setup_logger(name: str = "obb") -> CallableLogger:
    """Creates a preconfigured logger for scripts."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            fmt="[%(asctime)s] [%(levelname)s] %(message)s",
            datefmt="%H:%M:%S"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return CallableLogger(logger)


log = setup_logger("obb")


def _normalize_loaded_config(data) -> dict:
    """Normalizes config.json payload: fills missing __meta__ defaults and strips __meta__."""
    if not isinstance(data, dict):
        return {}
    raw_meta = data.get("__meta__")
    out = {str(k): v for k, v in data.items() if str(k) != "__meta__"}
    if isinstance(raw_meta, dict):
        for raw_k, meta_entry in raw_meta.items():
            key = str(raw_k)
            if not key or key == "__meta__" or not isinstance(meta_entry, dict):
                continue
            if key not in out and "default" in meta_entry:
                out[key] = meta_entry["default"]
            if key in out and isinstance(out[key], (int, float)) and not isinstance(out[key], bool):
                min_v = meta_entry.get("min")
                max_v = meta_entry.get("max")
                if isinstance(min_v, (int, float)) and not isinstance(min_v, bool) and out[key] < min_v:
                    out[key] = int(min_v) if isinstance(out[key], int) and isinstance(min_v, int) else min_v
                if isinstance(max_v, (int, float)) and not isinstance(max_v, bool) and out[key] > max_v:
                    out[key] = int(max_v) if isinstance(out[key], int) and isinstance(max_v, int) else max_v
    return out


def get_config(path: str = "config.json") -> dict:
    """Loads configuration parameters from config.json."""
    import json
    from pathlib import Path
    from . import _vfs
    if _vfs.is_active():
        norm = _vfs.normalize_key(path)
        if norm == "config.json" or Path(path).name == "config.json":
            return _normalize_loaded_config(_vfs.get_ram_config())
        raw = _vfs.get_asset_bytes(path)
        if raw is not None:
            try:
                return _normalize_loaded_config(json.loads(raw.decode("utf-8")))
            except Exception:
                return {}
    p = Path(path)
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                return _normalize_loaded_config(json.load(f))
        except Exception:
            return {}
    return {}


class _ConfigProxy(dict):
    """Thread-safe dynamic dictionary proxy that reloads config.json when changed."""

    def __init__(self, path: str = "config.json"):
        super().__init__()
        self._path = path
        self._lock = threading.RLock()
        self._cached_sig: tuple[int, int] | None = None
        self._load(force=True)

    def _load(self, force: bool = False):
        import json
        from pathlib import Path
        from . import _vfs

        with self._lock:
            if _vfs.is_active():
                data = get_config(self._path)
                self._cached_sig = None
                self.clear()
                self.update(data)
                return

            p = Path(self._path)
            try:
                st = p.stat()
                sig = (int(st.st_mtime_ns), int(st.st_size))
            except OSError:
                self._cached_sig = None
                self.clear()
                return

            if not force and self._cached_sig == sig:
                return

            if st.st_size == 0 and self._cached_sig is not None:
                return

            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                data = _normalize_loaded_config(raw)
                st_after = p.stat()
                sig = (int(st_after.st_mtime_ns), int(st_after.st_size))
            except Exception:
                # Keep previous valid snapshot if file is currently being rewritten
                if self._cached_sig is not None:
                    return
                data = {}

            self._cached_sig = sig
            self.clear()
            self.update(data)

    def reload(self):
        self._load(force=True)
        return self

    def get(self, key, default=None):
        with self._lock:
            self._load()
            return super().get(key, default)

    def __getitem__(self, key):
        with self._lock:
            self._load()
            return super().__getitem__(key)

    def __contains__(self, key):
        with self._lock:
            self._load()
            return super().__contains__(key)

    def copy(self):
        with self._lock:
            self._load()
            return dict(super().items())

    def keys(self):
        with self._lock:
            self._load()
            return list(super().keys())

    def items(self):
        with self._lock:
            self._load()
            return list(super().items())

    def values(self):
        with self._lock:
            self._load()
            return list(super().values())

    def __iter__(self):
        with self._lock:
            self._load()
            return iter(list(super().keys()))

    def __len__(self):
        with self._lock:
            self._load()
            return super().__len__()


config = _ConfigProxy("config.json")
