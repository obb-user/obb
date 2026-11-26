"""
obb Time Module - High-Precision & Humanized Timing Utilities.
Provides human-like sleeps, stopwatches, cooldowns, wait conditions, and benchmarking.
"""
from __future__ import annotations

import datetime as _datetime
import random as _random
import time as _time
from collections.abc import Callable
from typing import Any


class Timer:
    """Секундомер для замера прошедшего времени."""

    def __init__(self):
        self._start = _time.perf_counter()

    @property
    def elapsed(self) -> float:
        """Прошедшее время в секундах с момента запуска или сброса."""
        return _time.perf_counter() - self._start

    @property
    def elapsed_ms(self) -> float:
        """Прошедшее время в миллисекундах."""
        return self.elapsed * 1000.0

    def reset(self) -> float:
        """Сбрасывает таймер на ноль и возвращает время, прошедшее до сброса."""
        now = _time.perf_counter()
        prev = now - self._start
        self._start = now
        return prev

    restart = reset

    def __str__(self) -> str:
        s = self.elapsed
        if s < 1.0:
            return f"{s * 1000.0:.1f}ms"
        return f"{s:.2f}s"

    def __repr__(self) -> str:
        return f"<Timer elapsed={self.elapsed:.3f}s>"


class Cooldown:
    """Управление кулдаунами способностей, действий и интервалов."""

    def __init__(self, duration: float, ready_at_start: bool = True):
        self.duration = float(duration)
        self._last_trigger = 0.0 if ready_at_start else _time.perf_counter()

    @property
    def ready(self) -> bool:
        """True, если кулдаун завершился и действие можно выполнять."""
        return (_time.perf_counter() - self._last_trigger) >= self.duration

    def is_ready(self) -> bool:
        """Алиас для свойства ready."""
        return self.ready

    @property
    def remaining(self) -> float:
        """Сколько секунд осталось до окончания кулдауна (0.0, если готов)."""
        rem = self.duration - (_time.perf_counter() - self._last_trigger)
        return max(0.0, rem)

    def reset(self):
        """Перезапускает кулдаун (помечает действие как только что выполненное)."""
        self._last_trigger = _time.perf_counter()

    use = reset
    trigger = reset

    def __bool__(self) -> bool:
        return self.ready

    def __repr__(self) -> str:
        return f"<Cooldown duration={self.duration}s ready={self.ready} remaining={self.remaining:.2f}s>"


class _MeasureContext:
    """Контекстный менеджер для замера времени выполнения блока кода."""

    def __init__(self, name: str = "Operation", log_func: Callable[[str], None] | None = None):
        self.name = name
        self.log_func = log_func
        self._start = 0.0
        self.elapsed = 0.0
        self.elapsed_ms = 0.0

    def __enter__(self):
        self._start = _time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.elapsed = _time.perf_counter() - self._start
        self.elapsed_ms = self.elapsed * 1000.0
        msg = f"[Time] {self.name}: {self.elapsed_ms:.2f} ms ({self.elapsed:.3f} s)"
        if self.log_func:
            self.log_func(msg)
        else:
            try:
                from .utils import log
                log.info(msg)
            except Exception:
                print(msg)


class Time:
    """Модуль времени obb для задержек, секундомеров, кулдаунов и ожиданий."""

    @staticmethod
    def sleep(seconds: float, max_seconds: float | None = None) -> float:
        """Человекоподобная пауза с естественной рандомизацией.
        
        Args:
            seconds: Длительность в секундах (или минимальная граница).
            max_seconds: Верхняя граница случайной паузы. Если передано,
                         время выбирается случайно между seconds и max_seconds.
                         
        Returns:
            Фактическое время сна в секундах.
        """
        if max_seconds is not None:
            low = min(float(seconds), float(max_seconds))
            high = max(float(seconds), float(max_seconds))
            dur = _random.uniform(low, high)
        else:
            # Тонкий микро-джиттер (+- 15 мс) для естественности действий
            dur = max(0.0, float(seconds) + _random.uniform(-0.015, 0.015))

        _time.sleep(dur)
        return dur

    @staticmethod
    def sleep_ms(ms: float | int, max_ms: float | int | None = None) -> float:
        """Пауза в миллисекундах.
        
        Пример:
            Time.sleep_ms(150)        # ~150 мс
            Time.sleep_ms(100, 250)   # случайно от 100 до 250 мс
        """
        s = float(ms) / 1000.0
        max_s = float(max_ms) / 1000.0 if max_ms is not None else None
        return Time.sleep(s, max_s) * 1000.0

    @staticmethod
    def timer() -> Timer:
        """Создает новый секундомер для замера времени."""
        return Timer()

    stopwatch = timer

    @staticmethod
    def cooldown(seconds: float, ready_at_start: bool = True) -> Cooldown:
        """Создает кулдаун на указанное количество секунд.
        
        Args:
            seconds: Длительность перезарядки в секундах.
            ready_at_start: Готов ли кулдаун сразу в момент создания (по умолчанию True).
        """
        return Cooldown(seconds, ready_at_start=ready_at_start)

    @staticmethod
    def wait_until(predicate: Callable[[], Any], timeout: float = 10.0, step: float = 0.1) -> Any:
        """Ожидает, пока функция predicate() не вернет истинное (truthy) значение.
        
        Args:
            predicate: Функция проверки условия (например, lambda: Screen.find("btn.png")).
            timeout: Максимальное время ожидания в секундах.
            step: Интервал между проверками в секундах.
            
        Returns:
            Результат функции predicate(), если условие выполнено, иначе None.
        """
        deadline = _time.perf_counter() + float(timeout)
        while _time.perf_counter() < deadline:
            res = predicate()
            if res:
                return res
            _time.sleep(step)
        return None

    @staticmethod
    def wait_while(predicate: Callable[[], Any], timeout: float = 10.0, step: float = 0.1) -> bool:
        """Ожидает, пока функция predicate() не перестанет возвращать истинное значение.
        
        Args:
            predicate: Функция проверки (например, lambda: Screen.find("loading.png")).
            timeout: Максимальное время ожидания в секундах.
            step: Интервал между проверками в секундах.
            
        Returns:
            True, если условие исчезло до таймаута; False, если таймаут истек.
        """
        deadline = _time.perf_counter() + float(timeout)
        while _time.perf_counter() < deadline:
            if not predicate():
                return True
            _time.sleep(step)
        return not bool(predicate())

    @staticmethod
    def measure(name: str = "Operation", log_func: Callable[[str], None] | None = None) -> _MeasureContext:
        """Контекстный менеджер для замера времени выполнения блока кода.
        
        Пример:
            with Time.measure("Поиск кнопок"):
                Screen.find_all("btn.png")
        """
        return _MeasureContext(name, log_func)

    @staticmethod
    def now(fmt: str = "%H:%M:%S") -> str:
        """Возвращает текущее локальное время строкой в заданном формате."""
        return _datetime.datetime.now().strftime(fmt)

    @staticmethod
    def timestamp() -> float:
        """Возвращает текущий Unix timestamp в секундах (float)."""
        return _time.time()

    @staticmethod
    def timestamp_ms() -> int:
        """Возвращает текущий Unix timestamp в миллисекундах (int)."""
        return int(_time.time() * 1000)
