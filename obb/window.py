import ctypes
import sys
import time
from typing import List, Optional

import pygetwindow as gw

from .geometry import Point, Region


def _win32_force_activate(hwnd: int):
    """Forcefully brings window to foreground on Windows."""
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    # Restore window if minimized
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)


class Window:
    """Window management and position binding."""

    def __init__(self, raw_win):
        self._win = raw_win

    @property
    def title(self) -> str:
        return self._win.title or ""

    @property
    def rect(self) -> Region:
        """Returns the window bounding Region (x, y, width, height)."""
        return Region(
            x=int(self._win.left),
            y=int(self._win.top),
            width=int(self._win.width),
            height=int(self._win.height)
        )

    @property
    def center(self) -> Point:
        return self.rect.center

    @property
    def is_active(self) -> bool:
        return getattr(self._win, "isActive", False)

    @property
    def is_minimized(self) -> bool:
        return getattr(self._win, "isMinimized", False)

    def activate(self) -> bool:
        """Brings the window to the foreground and focuses it."""
        try:
            if hasattr(self._win, "_hWnd") and self._win._hWnd:
                _win32_force_activate(self._win._hWnd)
            else:
                self._win.activate()
            time.sleep(0.1)
            return True
        except Exception:
            return False

    def minimize(self):
        self._win.minimize()

    def maximize(self):
        self._win.maximize()

    def restore(self):
        self._win.restore()

    def close(self):
        self._win.close()

    def move_to(self, x: int, y: int):
        self._win.moveTo(x, y)

    def resize(self, width: int, height: int):
        self._win.resizeTo(width, height)

    def __repr__(self) -> str:
        return f"Window(title={self.title!r}, rect={self.rect})"

    @classmethod
    def find(cls, title_query: str) -> Optional["Window"]:
        """Finds the first window whose title contains title_query (case-insensitive)."""
        q = title_query.strip().lower()
        for win in gw.getAllWindows():
            if win.title and q in win.title.lower():
                return cls(win)
        return None

    @classmethod
    def all(cls, filter_query: str = "") -> List["Window"]:
        """Returns all open top-level windows matching query."""
        q = filter_query.strip().lower()
        results = []
        for win in gw.getAllWindows():
            if not win.title:
                continue
            if not q or q in win.title.lower():
                results.append(cls(win))
        return results

    @classmethod
    def active(cls) -> Optional["Window"]:
        """Returns the currently active foreground window."""
        win = gw.getActiveWindow()
        if win:
            return cls(win)
        return None
