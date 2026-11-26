from pathlib import Path
import random
import time
from typing import Optional, Tuple, Union

from .geometry import Point, Region
from .native_input import (
    get_cursor_position,
    mouse_move_to,
    mouse_move_rel,
    mouse_button_down,
    mouse_button_up,
    mouse_click,
    mouse_scroll,
)
from .time import Time


def _resolve_target(target: Union[Point, Region, Tuple[int, int], None], human: bool = False) -> Point:
    """Преобразует цель в координаты Point.
    
    При target=Region и human=True добавляет реалистичное случайное смещение
    внутрь области. При human=False возвращает точный центр области.
    """
    if target is None:
        return Mouse.position()

    if isinstance(target, (str, Path)):
        raise TypeError(
            f"Класс Mouse не принимает путь к изображению напрямую ({target!r}). "
            "Сначала найдите объект на экране через `Screen.find(...)`, например:\n"
            "    pt = Screen.find('button.png')\n"
            "    if pt:\n"
            "        Mouse.click(pt)"
        )

    if isinstance(target, Point):
        return target

    if isinstance(target, (tuple, list)) and len(target) >= 2:
        return Point(int(target[0]), int(target[1]))

    if isinstance(target, Region):
        if human:
            # Небольшое случайное смещение от центра для человечности
            jitter_x = random.randint(-max(1, target.width // 6), max(1, target.width // 6))
            jitter_y = random.randint(-max(1, target.height // 6), max(1, target.height // 6))
            return Point(target.center.x + jitter_x, target.center.y + jitter_y)
        return target.center

    raise TypeError(
        f"Неверный тип цели мыши: {type(target).__name__}. "
        "Ожидается Point, Region, кортеж (x, y) или None."
    )


def _bezier_curve(p0: Tuple[float, float], p1: Tuple[float, float], p2: Tuple[float, float], p3: Tuple[float, float], t: float) -> Tuple[float, float]:
    """Вычисляет координату кубической кривой Безье в точке t (0.0 .. 1.0)."""
    u = 1.0 - t
    tt = t * t
    uu = u * u
    uuu = uu * u
    ttt = tt * t

    x = uuu * p0[0] + 3 * uu * t * p1[0] + 3 * u * tt * p2[0] + ttt * p3[0]
    y = uuu * p0[1] + 3 * uu * t * p1[1] + 3 * u * tt * p2[1] + ttt * p3[1]
    return (x, y)


class Mouse:
    """Управление курсором мыши и кликами на базе нативного движка WinAPI SendInput.
    
    Поддерживает абсолютные координаты с учетом Per-Monitor DPI, относительные смещения
    (move_rel) для 3D-игр и вращения камеры, а также естественные кривые Безье (human=True).
    Работает без задержек и без зависимостей от PyAutoGUI.
    """

    @staticmethod
    def position() -> Point:
        """Возвращает текущие координаты курсора мыши на экране в виде Point(x, y)."""
        x, y = get_cursor_position()
        return Point(x, y)

    @classmethod
    def move(
        cls,
        target: Union[Point, Region, Tuple[int, int]],
        duration: Optional[float] = None,
        human: bool = False,
        **kwargs,
    ) -> bool:
        """Перемещает курсор мыши в указанную точку или область.
        
        Args:
            target: Целевая точка: Point(x, y), кортеж (x, y) или Region(x, y, w, h).
            duration: Время перемещения в секундах. Если None, рассчитывается динамически.
            human: Включает плавное движение по кривой Безье с микро-погрешностью как у человека.
                   По умолчанию False (мгновенное перемещение в цель). Также поддерживается человечность=True.
            
        Returns:
            True после завершения перемещения.
        """
        is_human = bool(human or kwargs.get("человечность", False) or kwargs.get("human_like", False))
        # Поддержка синтаксиса Mouse.move(x, y) как в PyAutoGUI
        if isinstance(target, (int, float)) and isinstance(duration, (int, float)):
            target = Point(int(target), int(duration))
            duration = kwargs.pop("duration", None)

        dest = _resolve_target(target, human=is_human)
        start = cls.position()
        dist = start.distance_to(dest)

        if dist < 3 or not is_human:
            mouse_move_to(dest.x, dest.y)
            return True

        if duration is None:
            # Динамическая длительность для плавного перемещения
            duration = max(0.12, min(0.65, (dist / 1400.0) * 0.45 + random.uniform(0.08, 0.18)))

        # Генерируем 2 опорные контрольные точки кривой Безье со случайным отклонением
        dx = dest.x - start.x
        dy = dest.y - start.y
        dev = max(15.0, dist * 0.2)

        ctrl1 = (
            start.x + dx * 0.25 + random.uniform(-dev, dev),
            start.y + dy * 0.25 + random.uniform(-dev, dev),
        )
        ctrl2 = (
            start.x + dx * 0.75 + random.uniform(-dev, dev),
            start.y + dy * 0.75 + random.uniform(-dev, dev),
        )

        steps = max(15, int(duration * 60))
        sleep_step = duration / steps
        t0 = time.time()

        for step in range(1, steps + 1):
            t = step / steps
            ease_t = t * t * (3.0 - 2.0 * t)
            nx, ny = _bezier_curve((start.x, start.y), ctrl1, ctrl2, (dest.x, dest.y), ease_t)
            mouse_move_to(int(round(nx)), int(round(ny)))
            elapsed = time.time() - t0
            expected = step * sleep_step
            if expected > elapsed:
                time.sleep(expected - elapsed)

        mouse_move_to(dest.x, dest.y)
        return True

    @classmethod
    def move_rel(cls, dx: int, dy: int) -> bool:
        """Перемещает курсор относительно текущей позиции на (dx, dy).
        
        Критически важно для 3D-игр (Minecraft, шутеры, MMO, вращение камеры),
        где курсор захвачен по центру экрана или скрыт, и игра считывает
        относительные смещения (delta) через RawInput / DirectInput.
        """
        return mouse_move_rel(int(dx), int(dy))

    @classmethod
    def move_by(cls, dx: int, dy: int) -> bool:
        """Алиас для move_rel: относительное смещение курсора на (dx, dy)."""
        return cls.move_rel(dx, dy)

    @classmethod
    def click(
        cls,
        target: Union[Point, Region, Tuple[int, int], None] = None,
        button: str = "left",
        clicks: int = 1,
        interval: float = 0.08,
        human: bool = False,
        delay: Optional[Union[int, float]] = None,
        **kwargs,
    ) -> bool:
        """Выполняет клик мыши по цели или текущему положению курсора.
        
        Args:
            target: Точка клика: Point(x, y), кортеж (x, y), Region (клик в центр)
                    или None (клик по текущему положению мыши).
            button: Кнопка мыши: 'left' ('лкм', 'левая'), 'right' ('пкм', 'правая'), 'middle' ('скм', 'средняя').
            clicks: Количество кликов (1 для одиночного, 2 для двойного).
            interval: Пауза в секундах между кликами при clicks > 1 (по умолчанию 0.08).
            human: Плавное человечное движение мыши перед кликом. По умолчанию False (клик мгновенный).
                   Также принимается параметр человечность=True.
            delay: Дополнительная пауза (в секундах) после завершения клика (например, delay=0.5).
            
        Returns:
            True при успешном завершении клика.
        """
        is_human = bool(human or kwargs.get("человечность", False) or kwargs.get("human_like", False))
        # Поддержка синтаксиса Mouse.click(x, y) как в PyAutoGUI
        if isinstance(target, (int, float)) and isinstance(button, (int, float)):
            target = Point(int(target), int(button))
            button = kwargs.pop("button", "left")

        if target is not None:
            dest = _resolve_target(target, human=is_human)
            cls.move(dest, human=is_human)

        if is_human:
            # Небольшая естественная пауза перед нажатием
            time.sleep(random.uniform(0.02, 0.04))

        mouse_click(button=button, clicks=clicks, interval=interval)

        if delay is not None:
            Time.sleep(delay)
        return True

    @classmethod
    def double_click(
        cls,
        target: Union[Point, Region, Tuple[int, int], None] = None,
        human: bool = False,
        delay: Optional[Union[int, float]] = None,
        **kwargs,
    ) -> bool:
        """Выполняет двойной клик левой кнопкой мыши.
        
        Args:
            target: Point, кортеж (x, y), Region или None (текущая позиция).
            human: Плавное человечное движение. По умолчанию False (мгновенно).
            delay: Пауза в секундах после клика.
        """
        return cls.click(target=target, button="left", clicks=2, interval=0.08, human=human, delay=delay, **kwargs)

    @classmethod
    def right_click(
        cls,
        target: Union[Point, Region, Tuple[int, int], None] = None,
        human: bool = False,
        delay: Optional[Union[int, float]] = None,
        **kwargs,
    ) -> bool:
        """Выполняет клик правой кнопкой мыши.
        
        Args:
            target: Point, кортеж (x, y), Region или None (текущая позиция).
            human: Плавное человечное движение. По умолчанию False (мгновенно).
            delay: Пауза в секундах после клика.
        """
        return cls.click(target=target, button="right", clicks=1, human=human, delay=delay, **kwargs)

    @classmethod
    def down(cls, button: str = "left"):
        """Зажимает и удерживает кнопку мыши ('left', 'right', 'middle', 'лкм', 'пкм', 'скм')."""
        mouse_button_down(button=button)

    @classmethod
    def up(cls, button: str = "left"):
        """Отпускает зажатую ранее кнопку мыши."""
        mouse_button_up(button=button)

    @classmethod
    def drag(
        cls,
        start: Union[Point, Tuple[int, int]],
        end: Union[Point, Tuple[int, int]],
        duration: Optional[float] = None,
        button: str = "left",
        human: bool = False,
        **kwargs,
    ) -> bool:
        """Перетаскивает объект из координаты start в координату end с зажатой кнопкой.
        
        Args:
            start: Начальная точка: Point или (x, y).
            end: Конечная точка: Point или (x, y).
            duration: Время перетаскивания (сек).
            button: Кнопка мыши ('left', 'right').
            human: Плавность движения (по умолчанию False).
        """
        is_human = bool(human or kwargs.get("человечность", False) or kwargs.get("human_like", False))
        s = _resolve_target(start, human=is_human)
        e = _resolve_target(end, human=is_human)
        if not s or not e:
            return False

        cls.move(s, human=is_human)
        if is_human:
            time.sleep(random.uniform(0.03, 0.06))
        cls.down(button=button)
        if is_human:
            time.sleep(random.uniform(0.03, 0.06))
        cls.move(e, duration=duration, human=is_human)
        if is_human:
            time.sleep(random.uniform(0.03, 0.06))
        cls.up(button=button)
        return True

    @classmethod
    def scroll(cls, clicks: int, target: Optional[Union[Point, Tuple[int, int]]] = None):
        """Прокручивает вертикальное колесико мыши.
        
        Args:
            clicks: Количество шагов прокрутки (положительное — вверх, отрицательное — вниз).
            target: Опциональная точка Point или (x, y), куда сначала навести мышь.
        """
        if target is not None:
            cls.move(target, human=False)
        mouse_scroll(clicks)
