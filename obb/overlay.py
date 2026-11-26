"""
Модуль: Оверлей экрана (Screen Overlay).

Создает прозрачное, невидимое для кликов (click-through) полноэкранное окно поверх всех окон,
позволяющее выводить в реальном времени BBox (рамки), точки/прицелы и HUD-текст для визуализации
работы робота без помех для пользователя и игры.

Окно исключено из захвата экрана Windows (WDA_EXCLUDEFROMCAPTURE), поэтому рамки
видны глазу человека, но не попадают на скриншоты Screen.shot(), не сбивая распознавание.
"""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from typing import Optional, Tuple, Union

from .geometry import Color, Point, Region

logger = logging.getLogger(__name__)

TRANS_COLOR = "#000001"

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

WDA_EXCLUDEFROMCAPTURE = 0x00000011

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


class _OverlayCore:
    _instance: Optional[_OverlayCore] = None
    _lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> _OverlayCore:
        with cls._lock:
            if cls._instance is None:
                cls._instance = _OverlayCore()
            return cls._instance

    def __init__(self):
        self._cmd_queue: queue.Queue = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._ready_event = threading.Event()
        self._running = False
        self._timers: dict[str, str] = {}
        self.vx = 0
        self.vy = 0

    def ensure_running(self):
        if not self._running or self._thread is None or not self._thread.is_alive():
            self._ready_event.clear()
            self._running = True
            self._thread = threading.Thread(target=self._worker, daemon=True, name="obbOverlayThread")
            self._thread.start()
            self._ready_event.wait(timeout=2.0)

    def _worker(self):
        try:
            import tkinter as tk
        except ImportError:
            logger.warning("[Overlay] tkinter не доступен, оверлей отключен")
            self._running = False
            self._ready_event.set()
            return

        try:
            user32 = ctypes.windll.user32
            vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
            vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
            vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
            vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        except Exception:
            vx, vy, vw, vh = 0, 0, 1920, 1080

        self.vx = vx
        self.vy = vy

        try:
            root = tk.Tk()
            root.overrideredirect(True)
            root.geometry(f"{vw}x{vh}+{vx}+{vy}")
            root.attributes("-transparentcolor", TRANS_COLOR)
            root.attributes("-topmost", True)
            root.config(bg=TRANS_COLOR)

            canvas = tk.Canvas(root, bg=TRANS_COLOR, highlightthickness=0, width=vw, height=vh)
            canvas.pack(fill="both", expand=True)
            root.update()

            hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(
                hwnd,
                GWL_EXSTYLE,
                style | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            )

            # Исключаем оверлей из захвата экрана BitBlt / mss (WDA_EXCLUDEFROMCAPTURE)
            try:
                if hasattr(user32, 'SetWindowDisplayAffinity'):
                    user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
            except Exception:
                pass
        except Exception as e:
            logger.warning("[Overlay] Не удалось создать прозрачное окно: %s", e)
            self._running = False
            self._ready_event.set()
            return

        self._root = root
        self._canvas = canvas
        self._ready_event.set()

        _font_cache = {}

        def _get_font(size: int = 9):
            if size not in _font_cache:
                try:
                    import tkinter.font as tkfont
                    _font_cache[size] = tkfont.Font(root, family="Segoe UI", size=size, weight="bold")
                except Exception:
                    return ("Segoe UI", size, "bold")
            return _font_cache[size]

        def _cancel_timer(tag: str):
            tid = self._timers.pop(tag, None)
            if tid:
                try:
                    root.after_cancel(tid)
                except Exception:
                    pass

        def _clear_tag(tag: str):
            _cancel_timer(tag)
            try:
                canvas.delete(tag)
            except Exception:
                pass

        def _poll():
            if not self._running:
                try:
                    root.quit()
                    root.destroy()
                except Exception:
                    pass
                return

            try:
                while True:
                    cmd_type, payload = self._cmd_queue.get_nowait()
                    if cmd_type == "rect":
                        tag = payload["tag"]
                        _clear_tag(tag)
                        rx = payload["x"] - vx
                        ry = payload["y"] - vy
                        rw = payload["w"]
                        rh = payload["h"]
                        col = payload["color"]
                        th = payload["thickness"]
                        canvas.create_rectangle(rx, ry, rx + rw, ry + rh, outline=col, width=th, tags=tag)

                        if payload.get("show_center"):
                            cx = rx + rw // 2
                            cy = ry + rh // 2
                            canvas.create_line(cx - 6, cy, cx + 7, cy, fill=col, width=th, tags=tag)
                            canvas.create_line(cx, cy - 6, cx, cy + 7, fill=col, width=th, tags=tag)
                            canvas.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill=col, outline="", tags=tag)

                        label_text = payload.get("text", "")
                        if label_text:
                            tid = canvas.create_text(
                                rx,
                                max(5, ry - 18),
                                text=f" {label_text} ",
                                fill="#FFFFFF",
                                font=_get_font(9),
                                anchor="nw",
                                tags=tag,
                            )
                            bbox = canvas.bbox(tid)
                            if bbox:
                                pad = 2
                                bid = canvas.create_rectangle(
                                    bbox[0] - pad,
                                    bbox[1] - pad,
                                    bbox[2] + pad,
                                    bbox[3] + pad,
                                    fill="#09090B",
                                    outline=col,
                                    width=1,
                                    tags=tag,
                                )
                                canvas.tag_lower(bid, tid)

                        dur = payload.get("duration_ms", 0)
                        if dur > 0:
                            timer_id = root.after(dur, lambda t=tag: _clear_tag(t))
                            self._timers[tag] = timer_id

                    elif cmd_type == "point":
                        tag = payload["tag"]
                        _clear_tag(tag)
                        cx = payload["x"] - vx
                        cy = payload["y"] - vy
                        r = payload["radius"]
                        col = payload["color"]
                        th = payload["thickness"]
                        canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col, width=th, fill="", tags=tag)
                        canvas.create_line(cx - r - 4, cy, cx + r + 5, cy, fill=col, width=1, tags=tag)
                        canvas.create_line(cx, cy - r - 4, cx, cy + r + 5, fill=col, width=1, tags=tag)

                        label_text = payload.get("text", "")
                        if label_text:
                            tid = canvas.create_text(
                                cx + r + 6,
                                cy,
                                text=f" {label_text} ",
                                fill="#FFFFFF",
                                font=_get_font(9),
                                anchor="w",
                                tags=tag,
                            )
                            bbox = canvas.bbox(tid)
                            if bbox:
                                pad = 2
                                bid = canvas.create_rectangle(
                                    bbox[0] - pad,
                                    bbox[1] - pad,
                                    bbox[2] + pad,
                                    bbox[3] + pad,
                                    fill="#09090B",
                                    outline=col,
                                    width=1,
                                    tags=tag,
                                )
                                canvas.tag_lower(bid, tid)

                        dur = payload.get("duration_ms", 0)
                        if dur > 0:
                            timer_id = root.after(dur, lambda t=tag: _clear_tag(t))
                            self._timers[tag] = timer_id

                    elif cmd_type == "text":
                        tag = payload["tag"]
                        _clear_tag(tag)
                        tx = payload["x"] - vx
                        ty = payload["y"] - vy
                        col = payload["color"]
                        fsize = payload.get("font_size", 11)
                        content = payload["text"]
                        tid = canvas.create_text(
                            tx,
                            ty,
                            text=f" {content} ",
                            fill=col,
                            font=_get_font(fsize),
                            anchor="nw",
                            tags=tag,
                        )
                        bbox = canvas.bbox(tid)
                        if bbox:
                            pad = 3
                            bid = canvas.create_rectangle(
                                bbox[0] - pad,
                                bbox[1] - pad,
                                bbox[2] + pad,
                                bbox[3] + pad,
                                fill="#09090B",
                                outline=col,
                                width=1,
                                tags=tag,
                            )
                            canvas.tag_lower(bid, tid)

                        dur = payload.get("duration_ms", 0)
                        if dur > 0:
                            timer_id = root.after(dur, lambda t=tag: _clear_tag(t))
                            self._timers[tag] = timer_id

                    elif cmd_type == "clear":
                        tgt_tag = payload.get("tag")
                        if tgt_tag:
                            _clear_tag(tgt_tag)
                        else:
                            for t in list(self._timers.keys()):
                                _cancel_timer(t)
                            canvas.delete("all")

                    elif cmd_type == "close":
                        self._running = False
                        root.quit()
                        root.destroy()
                        return
            except queue.Empty:
                pass
            except Exception as e:
                logger.error("[Overlay] Ошибка в цикле обработки: %s", e)

            if self._running:
                root.after(16, _poll)

        root.after(16, _poll)
        try:
            root.mainloop()
        except Exception:
            pass

    def draw_rect(
        self,
        item_id: str = "main",
        x: int = 0,
        y: int = 0,
        w: int = 100,
        h: int = 100,
        color: str = "#00FF00",
        thickness: int = 2,
        text: str = "",
        show_center: bool = False,
        duration_ms: int = 0,
    ):
        self.ensure_running()
        tag = f"ov_{item_id or 'main'}"
        self._cmd_queue.put(
            (
                "rect",
                {
                    "tag": tag,
                    "x": int(x),
                    "y": int(y),
                    "w": max(1, int(w)),
                    "h": max(1, int(h)),
                    "color": color or "#00FF00",
                    "thickness": max(1, min(10, int(thickness or 2))),
                    "text": str(text or ""),
                    "show_center": bool(show_center),
                    "duration_ms": max(0, int(duration_ms or 0)),
                },
            )
        )

    def draw_point(
        self,
        item_id: str = "point",
        x: int = 0,
        y: int = 0,
        color: str = "#FF0000",
        radius: int = 6,
        thickness: int = 2,
        text: str = "",
        duration_ms: int = 0,
    ):
        self.ensure_running()
        tag = f"ov_{item_id or 'point'}"
        self._cmd_queue.put(
            (
                "point",
                {
                    "tag": tag,
                    "x": int(x),
                    "y": int(y),
                    "color": color or "#FF0000",
                    "radius": max(2, min(50, int(radius or 6))),
                    "thickness": max(1, min(10, int(thickness or 2))),
                    "text": str(text or ""),
                    "duration_ms": max(0, int(duration_ms or 0)),
                },
            )
        )

    def draw_text(
        self,
        item_id: str = "hud",
        x: int = 20,
        y: int = 20,
        text: str = "",
        color: str = "#FFFFFF",
        font_size: int = 11,
        duration_ms: int = 0,
    ):
        self.ensure_running()
        tag = f"ov_{item_id or 'hud'}"
        self._cmd_queue.put(
            (
                "text",
                {
                    "tag": tag,
                    "x": int(x),
                    "y": int(y),
                    "text": str(text or ""),
                    "color": color or "#FFFFFF",
                    "font_size": max(8, min(48, int(font_size or 11))),
                    "duration_ms": max(0, int(duration_ms or 0)),
                },
            )
        )

    def clear(self, item_id: str = "main"):
        tag = f"ov_{item_id or 'main'}"
        self._cmd_queue.put(("clear", {"tag": tag}))

    def clear_all(self):
        self._cmd_queue.put(("clear", {}))

    def close(self):
        self._cmd_queue.put(("close", {}))


class Overlay:
    """Визуальный оверлей экрана obb.
    
    Позволяет выводить рамки (BBox), точки и текст прямо поверх всех окон и игр.
    Окно не перехватывает клики мыши (click-through) и не мешает алгоритмам захвата экрана.
    """

    @classmethod
    def rect(
        cls,
        target: Union[Region, Tuple[int, int, int, int], int],
        y: Optional[int] = None,
        w: Optional[int] = None,
        h: Optional[int] = None,
        color: Union[str, Color] = "#00FF00",
        thickness: int = 2,
        text: str = "",
        show_center: bool = False,
        duration_ms: int = 0,
        id: str = "main",
    ):
        """Отображает прямоугольную рамку (BBox) на экране.
        
        Args:
            target: Объект Region, кортеж (x, y, w, h) или координата x.
            y: Координата Y (если target передан как число x).
            w: Ширина (если target передан как число x).
            h: Высота (если target передан как число x).
            color: Цвет рамки ('#00FF00', 'green', объект Color).
            thickness: Толщина линии в пикселях.
            text: Текстовая подпись над рамкой.
            show_center: Отображать ли перекрестие в центре рамки.
            duration_ms: Время показа в миллисекундах (0 = непрерывно до вызова clear).
            id: Уникальный идентификатор элемента (для обновления или удаления).
        """
        if isinstance(target, Region):
            rx, ry, rw, rh = target.x, target.y, target.width, target.height
        elif isinstance(target, (tuple, list)) and len(target) >= 4:
            rx, ry, rw, rh = int(target[0]), int(target[1]), int(target[2]), int(target[3])
        else:
            rx = int(target)
            ry = int(y or 0)
            rw = int(w or 100)
            rh = int(h or 100)

        col_str = color.to_hex() if isinstance(color, Color) else str(color)
        core = _OverlayCore.get_instance()
        core.draw_rect(
            item_id=id,
            x=rx,
            y=ry,
            w=rw,
            h=rh,
            color=col_str,
            thickness=thickness,
            text=text,
            show_center=show_center,
            duration_ms=duration_ms,
        )

    @classmethod
    def point(
        cls,
        target: Union[Point, Tuple[int, int], int],
        y: Optional[int] = None,
        color: Union[str, Color] = "#FF0000",
        radius: int = 6,
        thickness: int = 2,
        text: str = "",
        duration_ms: int = 0,
        id: str = "point",
    ):
        """Отображает точку / маркер-прицел на экране.
        
        Args:
            target: Объект Point, кортеж (x, y) или число x.
            y: Координата Y (если target передан как x).
            color: Цвет прицела.
            radius: Радиус окружности в пикселях.
            thickness: Толщина линий.
            text: Подпись рядом с точкой.
            duration_ms: Время показа в мс (0 = непрерывно).
            id: Идентификатор элемента.
        """
        if isinstance(target, Point):
            px, py = target.x, target.y
        elif isinstance(target, (tuple, list)) and len(target) >= 2:
            px, py = int(target[0]), int(target[1])
        else:
            px = int(target)
            py = int(y or 0)

        col_str = color.to_hex() if isinstance(color, Color) else str(color)
        core = _OverlayCore.get_instance()
        core.draw_point(
            item_id=id,
            x=px,
            y=py,
            color=col_str,
            radius=radius,
            thickness=thickness,
            text=text,
            duration_ms=duration_ms,
        )

    @classmethod
    def text(
        cls,
        text: str,
        x: int = 20,
        y: int = 20,
        color: Union[str, Color] = "#FFFFFF",
        font_size: int = 11,
        duration_ms: int = 0,
        id: str = "hud",
    ):
        """Отображает HUD-текст в заданной позиции экрана."""
        col_str = color.to_hex() if isinstance(color, Color) else str(color)
        core = _OverlayCore.get_instance()
        core.draw_text(
            item_id=id,
            x=x,
            y=y,
            text=text,
            color=col_str,
            font_size=font_size,
            duration_ms=duration_ms,
        )

    @classmethod
    def clear(cls, id: str = "main"):
        """Удаляет элемент оверлея по его ID."""
        core = _OverlayCore.get_instance()
        core.clear(item_id=id)

    @classmethod
    def clear_all(cls):
        """Очищает все элементы с экрана."""
        core = _OverlayCore.get_instance()
        core.clear_all()

    @classmethod
    def close(cls):
        """Полностью закрывает окно оверлея."""
        core = _OverlayCore.get_instance()
        core.close()
