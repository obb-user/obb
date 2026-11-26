"""
obb Native Input Engine - High-Performance WinAPI DirectInput / SendInput Engine.

Replaces PyAutoGUI completely with:
1. True Hardware Scan Codes (KEYEVENTF_SCANCODE) for 100% DirectX / DirectInput / Game compatibility.
2. UTF-16 Unicode injection (KEYEVENTF_UNICODE) for Russian / Cyrillic / Emoji without clipboard mangling.
3. Sub-millisecond execution (< 0.05ms) with zero artificial pauses (no 0.1s pyautogui delay).
4. Dual absolute & relative mouse movement (move_to with multi-monitor DPI awareness + move_rel for 3D game camera control).
5. Per-Monitor DPI Awareness V2 so coordinates are never distorted by Windows scaling.
"""
from __future__ import annotations

import ctypes
import random
import sys
import time
from typing import Optional, Set, Tuple, Union

_IS_WINDOWS = sys.platform == "win32"

# ── Event Flags & Constants ──
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

SIGNATURE = 0x0B075E1F

BUTTON_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, 0),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, 0),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, 0),
    "x1": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, 1),
    "x2": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, 2),
}

BUTTON_ALIASES = {
    "l": "left", "1": "left", "лкм": "left", "левая": "left",
    "r": "right", "2": "right", "пкм": "right", "правая": "right",
    "m": "middle", "3": "middle", "скм": "middle", "средняя": "middle",
    "wheel": "middle", "колесо": "middle",
}

# ── WinAPI ctypes Structures ──
if _IS_WINDOWS:
    from ctypes import wintypes

    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)

    # Enable Per-Monitor DPI Awareness V2 so Windows scaling (125%, 150%, 200%) doesn't distort mouse coordinates
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass

    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
    user32.MapVirtualKeyW.restype = wintypes.UINT
    user32.MapVirtualKeyExW.argtypes = (wintypes.UINT, wintypes.UINT, wintypes.HANDLE)
    user32.MapVirtualKeyExW.restype = wintypes.UINT
    user32.VkKeyScanExW.argtypes = (wintypes.WCHAR, wintypes.HANDLE)
    user32.VkKeyScanExW.restype = ctypes.c_short
    user32.LoadKeyboardLayoutW.argtypes = (wintypes.LPCWSTR, wintypes.UINT)
    user32.LoadKeyboardLayoutW.restype = wintypes.HANDLE

    # Pre-load US keyboard layout to reliably convert characters to hardware scan codes regardless of active layout
    _US_HKL = user32.LoadKeyboardLayoutW("00000409", 1)

else:
    user32 = None
    _US_HKL = None


def is_windows() -> bool:
    return _IS_WINDOWS and user32 is not None


# ── Hardware Scan Code (DirectInput / DirectX) Dictionary ──
# Reference: DirectInput scan code specifications (DIK_*)
SCANCODES: dict[str, int] = {
    # Letters (a-z)
    "a": 0x1E, "b": 0x30, "c": 0x2E, "d": 0x20, "e": 0x12, "f": 0x21,
    "g": 0x22, "h": 0x23, "i": 0x17, "j": 0x24, "k": 0x25, "l": 0x26,
    "m": 0x32, "n": 0x31, "o": 0x18, "p": 0x19, "q": 0x10, "r": 0x13,
    "s": 0x1F, "t": 0x14, "u": 0x16, "v": 0x2F, "w": 0x11, "x": 0x2D,
    "y": 0x15, "z": 0x2C,

    # Russian layout keys mapped to physical keyboard scan codes
    "й": 0x10, "ц": 0x11, "у": 0x12, "к": 0x13, "е": 0x14, "н": 0x15,
    "г": 0x16, "ш": 0x17, "щ": 0x18, "з": 0x19, "х": 0x1A, "ъ": 0x1B,
    "ф": 0x1E, "ы": 0x1F, "в": 0x20, "а": 0x21, "п": 0x22, "р": 0x23,
    "о": 0x24, "л": 0x25, "д": 0x26, "ж": 0x27, "э": 0x28,
    "я": 0x2C, "ч": 0x2D, "с": 0x2E, "м": 0x2F, "и": 0x30, "т": 0x31,
    "ь": 0x32, "б": 0x33, "ю": 0x34, "ё": 0x29,

    # Numbers
    "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06,
    "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B,

    # Punctuation & symbols
    "-": 0x0C, "minus": 0x0C,
    "=": 0x0D, "equals": 0x0D,
    "[": 0x1A, "]": 0x1B,
    ";": 0x27, "'": 0x28, "`": 0x29,
    "\\": 0x2B, ",": 0x33, ".": 0x34, "/": 0x35,

    # Control keys
    "esc": 0x01, "escape": 0x01,
    "tab": 0x0F,
    "enter": 0x1C, "return": 0x1C,
    "backspace": 0x0E,
    "space": 0x39, " ": 0x39,
    "capslock": 0x3A,
    "ctrl": 0x1D, "ctrlleft": 0x1D, "lctrl": 0x1D,
    "shift": 0x2A, "shiftleft": 0x2A, "lshift": 0x2A,
    "alt": 0x38, "altleft": 0x38, "lalt": 0x38,

    # Function keys
    "f1": 0x3B, "f2": 0x3C, "f3": 0x3D, "f4": 0x3E, "f5": 0x3F,
    "f6": 0x40, "f7": 0x41, "f8": 0x42, "f9": 0x43, "f10": 0x44,
    "f11": 0x57, "f12": 0x58,

    # Extended keys (require KEYEVENTF_EXTENDEDKEY)
    "ctrlright": 0x1D, "rctrl": 0x1D,
    "altright": 0x38, "ralt": 0x38,
    "shiftright": 0x36, "rshift": 0x36,
    "up": 0x48, "down": 0x50, "left": 0x4B, "right": 0x4D,
    "insert": 0x52, "delete": 0x53, "del": 0x53,
    "home": 0x47, "end": 0x4F,
    "pageup": 0x49, "pgup": 0x49,
    "pagedown": 0x51, "pgdn": 0x51,
    "printscreen": 0x37, "prtsc": 0x37,
    "numlock": 0x45,
    "numpadenter": 0x1C,
    "divide": 0x35,
    "win": 0x5B, "winleft": 0x5B, "winright": 0x5C,

    # Numpad
    "numpad0": 0x52, "numpad1": 0x4F, "numpad2": 0x50, "numpad3": 0x51,
    "numpad4": 0x4B, "numpad5": 0x4C, "numpad6": 0x4D, "numpad7": 0x47,
    "numpad8": 0x48, "numpad9": 0x49,
    "multiply": 0x37, "subtract": 0x4A, "add": 0x4E, "decimal": 0x53,
}

EXTENDED_KEYS: Set[str] = {
    "up", "down", "left", "right",
    "insert", "delete", "del", "home", "end", "pageup", "pagedown", "pgup", "pgdn",
    "rctrl", "ctrlright", "ralt", "altright",
    "numlock", "divide", "numpadenter",
    "win", "winleft", "winright", "apps",
}

KEY_ALIASES = {
    "control": "ctrl",
    "escape": "esc",
    "return": "enter",
    "ввод": "enter",
    "энтер": "enter",
    "пробел": "space",
    "шифт": "shift",
    "альт": "alt",
    "таб": "tab",
    "бэкспейс": "backspace",
    "стрелка_вверх": "up",
    "стрелка_вниз": "down",
    "стрелка_влево": "left",
    "стрелка_вправо": "right",
}

# Shifted characters mapping to their base key on standard US keyboards
SHIFT_CHARS = {
    '!': '1', '@': '2', '#': '3', '$': '4', '%': '5',
    '^': '6', '&': '7', '*': '8', '(': '9', ')': '0',
    '_': '-', '+': '=', '{': '[', '}': ']', '|': '\\',
    ':': ';', '"': "'", '<': ',', '>': '.', '?': '/',
    '~': '`'
}


def _attach_to_input_desktop() -> bool:
    """Attaches current thread to active input desktop if running in an isolated desktop."""
    if not is_windows():
        return False
    try:
        h_input = user32.OpenInputDesktop(0, False, 0x01FF)
        if h_input:
            user32.SetThreadDesktop(h_input)
            user32.CloseDesktop(h_input)
            return True
    except Exception:
        pass
    return False


# Auto-attach to input desktop on startup
if _IS_WINDOWS:
    _attach_to_input_desktop()


# ── Low-Level SendInput Dispatcher ──

def _send(inputs: list) -> int:
    """Dispatches a list of _INPUT events to the Windows input manager in a single system call."""
    if not is_windows():
        return 0
    count = len(inputs)
    if count == 0:
        return 0
    arr = (_INPUT * count)(*inputs)
    sent = user32.SendInput(count, arr, ctypes.sizeof(_INPUT))
    if sent != count:
        # Retry after attaching to input desktop (e.g. if spawned in an isolated runner desktop)
        if _attach_to_input_desktop():
            sent = user32.SendInput(count, arr, ctypes.sizeof(_INPUT))
            if sent == count:
                return sent

        # Resilient fallback to mouse_event / keybd_event if SendInput is blocked
        try:
            for inp in inputs:
                if inp.type == INPUT_MOUSE:
                    mi = inp.u.mi
                    user32.mouse_event(mi.dwFlags, mi.dx, mi.dy, mi.mouseData, mi.dwExtraInfo)
                elif inp.type == INPUT_KEYBOARD:
                    ki = inp.u.ki
                    user32.keybd_event(ki.wVk, ki.wScan, ki.dwFlags, ki.dwExtraInfo)
            return count
        except Exception as e:
            err = ctypes.get_last_error()
            raise OSError(err, f"Input injection failed: sent {sent}/{count} events (error {err}): {e}")
    return sent


def _mouse_event(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> _INPUT:
    return _INPUT(
        type=INPUT_MOUSE,
        u=_INPUTUNION(mi=_MOUSEINPUT(
            dx=int(dx),
            dy=int(dy),
            mouseData=int(data) & 0xFFFFFFFF,
            dwFlags=int(flags),
            time=0,
            dwExtraInfo=SIGNATURE,
        ))
    )


def _key_event(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    return _INPUT(
        type=INPUT_KEYBOARD,
        u=_INPUTUNION(ki=_KEYBDINPUT(
            wVk=int(vk),
            wScan=int(scan),
            dwFlags=int(flags),
            time=0,
            dwExtraInfo=SIGNATURE,
        ))
    )


# ── Virtual Screen & Coordinates Math ──

def get_virtual_screen() -> Tuple[int, int, int, int]:
    """Returns (left, top, width, height) of the combined desktop across all monitors."""
    if not is_windows():
        return 0, 0, 1920, 1080
    return (
        int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)),
        int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)),
    )


def to_normalized_coords(x: int, y: int) -> Tuple[int, int, bool]:
    """Translates desktop pixel coordinates into normalized 0..65535 space for SendInput."""
    left, top, width, height = get_virtual_screen()
    if width <= 1 or height <= 1:
        return 0, 0, False
    nx = int(round((int(x) - left) * 65535.0 / (width - 1)))
    ny = int(round((int(y) - top) * 65535.0 / (height - 1)))
    return max(0, min(65535, nx)), max(0, min(65535, ny)), True


# ── High-Performance Native Mouse API ──

def get_cursor_position() -> Tuple[int, int]:
    """Returns current mouse cursor position (x, y) on the screen."""
    if not is_windows():
        return 0, 0
    pt = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        return 0, 0
    return int(pt.x), int(pt.y)


def mouse_move_to(x: int, y: int) -> bool:
    """Moves cursor instantly to screen coordinate (x, y).

    Uses SetCursorPos for instant cursor placement and SendInput with MOUSEEVENTF_ABSOLUTE |
    MOUSEEVENTF_VIRTUALDESK for 100% compatibility with apps and games.
    """
    if not is_windows():
        return False
    try:
        user32.SetCursorPos(int(x), int(y))
    except Exception:
        pass
    nx, ny, ok = to_normalized_coords(x, y)
    if ok:
        _send([_mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, dx=nx, dy=ny)])
    return True


def mouse_move_rel(dx: int, dy: int) -> bool:
    """Moves mouse cursor relative to current position.

    Crucial for 3D games (FPS, MMO, camera control) where cursor is locked to screen center
    and game reads relative delta events directly from raw mouse input!
    """
    if not is_windows() or (dx == 0 and dy == 0):
        return False
    _send([_mouse_event(MOUSEEVENTF_MOVE, dx=int(dx), dy=int(dy))])
    return True


def mouse_button_down(button: str = "left", x: Optional[int] = None, y: Optional[int] = None) -> bool:
    """Presses and holds mouse button down."""
    if not is_windows():
        return False
    btn = BUTTON_ALIASES.get(str(button).lower(), str(button).lower())
    down_flag, _up_flag, data = BUTTON_FLAGS.get(btn, BUTTON_FLAGS["left"])
    if x is not None and y is not None:
        mouse_move_to(x, y)
    _send([_mouse_event(down_flag, data=data)])
    return True


def mouse_button_up(button: str = "left", x: Optional[int] = None, y: Optional[int] = None) -> bool:
    """Releases a held mouse button."""
    if not is_windows():
        return False
    btn = BUTTON_ALIASES.get(str(button).lower(), str(button).lower())
    _down_flag, up_flag, data = BUTTON_FLAGS.get(btn, BUTTON_FLAGS["left"])
    if x is not None and y is not None:
        mouse_move_to(x, y)
    _send([_mouse_event(up_flag, data=data)])
    return True


def mouse_click(
    button: str = "left",
    x: Optional[int] = None,
    y: Optional[int] = None,
    clicks: int = 1,
    interval: float = 0.0,
) -> int:
    """Clicks mouse button one or more times in a single batch without artificial delays."""
    if not is_windows():
        return 0
    btn = BUTTON_ALIASES.get(str(button).lower(), str(button).lower())
    down_flag, up_flag, data = BUTTON_FLAGS.get(btn, BUTTON_FLAGS["left"])
    if x is not None and y is not None:
        mouse_move_to(x, y)

    pair = [_mouse_event(down_flag, data=data), _mouse_event(up_flag, data=data)]
    total = max(1, int(clicks))
    gap = max(0.0, float(interval))

    for i in range(total):
        _send(pair)
        if gap and i < total - 1:
            time.sleep(gap)
    return total


def mouse_scroll(clicks: int, horizontal: bool = False) -> bool:
    """Scrolls mouse wheel. 1 step = 120 delta units."""
    if not is_windows():
        return False
    flag = MOUSEEVENTF_HWHEEL if horizontal else MOUSEEVENTF_WHEEL
    _send([_mouse_event(flag, data=int(clicks) * 120)])
    return True


# ── High-Performance Native Keyboard API (Hardware Scan Codes & Unicode) ──

def resolve_scancode(key: str) -> Tuple[int, bool]:
    """Resolves key name or character into hardware scan code and extended key flag."""
    k = str(key).strip().lower()
    k = KEY_ALIASES.get(k, k)
    is_ext = k in EXTENDED_KEYS

    if k in SCANCODES:
        return SCANCODES[k], is_ext

    # Dynamically resolve single characters via US keyboard layout
    if is_windows() and len(key) == 1 and _US_HKL:
        try:
            res = user32.VkKeyScanExW(ctypes.wintypes.WCHAR(key), _US_HKL)
            if res != -1:
                _mods, vk = divmod(res, 0x100)
                scan = user32.MapVirtualKeyW(vk, 0)
                if scan:
                    return scan, is_ext
        except Exception:
            pass
    return 0, is_ext


VK_CODES: dict[str, int] = {
    "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09,
    "enter": 0x0D, "return": 0x0D, "numpadenter": 0x0D,
    "backspace": 0x08,
    "space": 0x20, " ": 0x20,
    "capslock": 0x14,
    "ctrl": 0x11, "ctrlleft": 0xA2, "lctrl": 0xA2, "ctrlright": 0xA3, "rctrl": 0xA3,
    "shift": 0x10, "shiftleft": 0xA0, "lshift": 0xA0, "shiftright": 0xA1, "rshift": 0xA1,
    "alt": 0x12, "altleft": 0xA4, "lalt": 0xA4, "altright": 0xA5, "ralt": 0xA5,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "pageup": 0x21, "pgup": 0x21,
    "pagedown": 0x22, "pgdn": 0x22,
    "end": 0x23, "home": 0x24,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "insert": 0x2D, "delete": 0x2E, "del": 0x2E,
    "printscreen": 0x2C, "prtsc": 0x2C,
    "numlock": 0x90,
    "win": 0x5B, "winleft": 0x5B, "winright": 0x5C,
    "multiply": 0x6A, "add": 0x6B, "subtract": 0x6D, "decimal": 0x6E, "divide": 0x6F,
}


def resolve_vk(key: str, scan: int = 0) -> int:
    """Resolves a key name into a US Virtual-Key (VK_*) code."""
    k = str(key).strip().lower()
    k = KEY_ALIASES.get(k, k)
    if k in VK_CODES:
        return VK_CODES[k]
    if not is_windows():
        return 0
    if len(k) == 1 and _US_HKL:
        try:
            res = user32.VkKeyScanExW(ctypes.wintypes.WCHAR(k), _US_HKL)
            if res != -1:
                return int(res & 0xFF)
        except Exception:
            pass
    if scan:
        try:
            vk = user32.MapVirtualKeyExW(scan, 1, _US_HKL) if _US_HKL else user32.MapVirtualKeyW(scan, 1)
            if vk:
                return int(vk)
        except Exception:
            pass
    return 0


def is_key_pressed(key: str) -> bool:
    """Returns True if the given key is currently pressed (global WinAPI GetAsyncKeyState)."""
    if not is_windows():
        return False
    vk = resolve_vk(key)
    if not vk:
        scan, _ = resolve_scancode(key)
        vk = resolve_vk(key, scan)
    if not vk:
        return False
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def key_down(key: str, use_vk: bool = False) -> bool:
    """Presses and holds a key down using hardware scan codes (and optionally VK code)."""
    if not is_windows():
        return False
    scan, is_ext = resolve_scancode(key)
    if scan:
        ext_flag = KEYEVENTF_EXTENDEDKEY if is_ext else 0
        if use_vk:
            vk = resolve_vk(key, scan)
            _send([
                _key_event(vk=vk, scan=scan, flags=KEYEVENTF_SCANCODE | ext_flag),
                _key_event(vk=vk, scan=scan, flags=ext_flag),
            ])
        else:
            _send([_key_event(vk=0, scan=scan, flags=KEYEVENTF_SCANCODE | ext_flag)])
        return True
    return False


def key_up(key: str, use_vk: bool = False) -> bool:
    """Releases a held key using hardware scan codes (and optionally VK code)."""
    if not is_windows():
        return False
    scan, is_ext = resolve_scancode(key)
    if scan:
        ext_flag = KEYEVENTF_EXTENDEDKEY if is_ext else 0
        if use_vk:
            vk = resolve_vk(key, scan)
            _send([
                _key_event(vk=vk, scan=scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | ext_flag),
                _key_event(vk=vk, scan=scan, flags=KEYEVENTF_KEYUP | ext_flag),
            ])
        else:
            _send([_key_event(vk=0, scan=scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | ext_flag)])
        return True
    return False


def key_tap(key: str, hold_duration: float = 0.02, use_vk: bool = False) -> bool:
    """Presses and releases a key with hardware scan codes (and optionally VK code).

    hold_duration is the physical key hold time (default 20ms, realistic for games).
    """
    if not is_windows():
        return False
    scan, is_ext = resolve_scancode(key)
    if scan:
        ext_flag = KEYEVENTF_EXTENDEDKEY if is_ext else 0
        if use_vk:
            vk = resolve_vk(key, scan)
            _send([
                _key_event(vk=vk, scan=scan, flags=KEYEVENTF_SCANCODE | ext_flag),
                _key_event(vk=vk, scan=scan, flags=ext_flag),
            ])
            if hold_duration > 0:
                time.sleep(hold_duration)
            _send([
                _key_event(vk=vk, scan=scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | ext_flag),
                _key_event(vk=vk, scan=scan, flags=KEYEVENTF_KEYUP | ext_flag),
            ])
        else:
            down_flags = KEYEVENTF_SCANCODE | ext_flag
            up_flags = KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | ext_flag
            _send([_key_event(vk=0, scan=scan, flags=down_flags)])
            if hold_duration > 0:
                time.sleep(hold_duration)
            _send([_key_event(vk=0, scan=scan, flags=up_flags)])
        return True
    return False


def key_hotkey(*keys: str, hold_duration: float = 0.02) -> bool:
    """Executes a simultaneous key combination (e.g. 'ctrl', 'c' or 'shift', 'w')."""
    if not is_windows() or not keys:
        return False

    resolved = [resolve_scancode(k) for k in keys]
    down_batch = []
    for scan, is_ext in resolved:
        if scan:
            down_batch.append(_key_event(vk=0, scan=scan, flags=KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if is_ext else 0)))

    up_batch = []
    for scan, is_ext in reversed(resolved):
        if scan:
            up_batch.append(_key_event(vk=0, scan=scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if is_ext else 0)))

    if down_batch:
        _send(down_batch)
        if hold_duration > 0:
            time.sleep(hold_duration)
        _send(up_batch)
        return True
    return False


def type_unicode_char(char: str):
    """Sends a single Unicode character directly via KEYEVENTF_UNICODE in UTF-16."""
    units = char.encode("utf-16-le")
    batch = []
    for i in range(0, len(units), 2):
        code = units[i] | (units[i + 1] << 8)
        batch.append(_key_event(scan=code, flags=KEYEVENTF_UNICODE))
        batch.append(_key_event(scan=code, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    if batch:
        _send(batch)


def write_text(text: str, delay: float = 0.03, jitter: float = 0.01):
    """Types text naturally.

    Uses hardware scan codes for ASCII letters/numbers/symbols (with automatic Shift handling)
    and native WinAPI KEYEVENTF_UNICODE for Russian / Cyrillic / Emoji characters.
    """
    if not is_windows() or not text:
        return

    shift_scan, _ = resolve_scancode("shift")

    for ch in text:
        # Check if non-ASCII (Russian, emoji, special symbols)
        if ord(ch) > 127:
            type_unicode_char(ch)
        elif ch in SHIFT_CHARS:
            base_key = SHIFT_CHARS[ch]
            base_scan, is_ext = resolve_scancode(base_key)
            if base_scan and shift_scan:
                _send([
                    _key_event(vk=0, scan=shift_scan, flags=KEYEVENTF_SCANCODE),
                    _key_event(vk=0, scan=base_scan, flags=KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if is_ext else 0)),
                    _key_event(vk=0, scan=base_scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if is_ext else 0)),
                    _key_event(vk=0, scan=shift_scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP),
                ])
        elif ch.isupper() and ch.lower() in SCANCODES:
            base_scan, is_ext = resolve_scancode(ch.lower())
            if base_scan and shift_scan:
                _send([
                    _key_event(vk=0, scan=shift_scan, flags=KEYEVENTF_SCANCODE),
                    _key_event(vk=0, scan=base_scan, flags=KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if is_ext else 0)),
                    _key_event(vk=0, scan=base_scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if is_ext else 0)),
                    _key_event(vk=0, scan=shift_scan, flags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP),
                ])
        else:
            scan, is_ext = resolve_scancode(ch)
            if scan:
                key_tap(ch, hold_duration=0.01)
            else:
                type_unicode_char(ch)

        # Natural human delay between keystrokes
        if delay > 0:
            d = max(0.005, delay + random.uniform(-jitter, jitter))
            time.sleep(d)
