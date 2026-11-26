from __future__ import annotations

from .native_input import (
    is_key_pressed,
    key_down as _native_key_down,
)
from .native_input import (
    key_hotkey,
    key_tap,
    write_text,
)
from .native_input import (
    key_up as _native_key_up,
)
from .time import Time


class Keyboard:
    """High-Performance Native DirectInput & Game-Compatible Keyboard Automation.

    Полностью повторяет привычный синтаксис PyAutoGUI:
    - Keyboard.press(key, presses=1, interval=0.0, duration=0.02) -> нажать и отпустить (полный клик)
    - Keyboard.key_down(key) / Keyboard.keyDown(key) -> зажать клавишу
    - Keyboard.key_up(key) / Keyboard.keyUp(key) -> отпустить клавишу
    - Keyboard.hotkey(*keys) -> комбинация клавиш
    - Keyboard.write(text) -> ввод текста
    """

    @staticmethod
    def write(text: str, interval: float = 0.0):
        """Печатает текст через SendInput с полной поддержкой кириллицы (Unicode) и игр.

        Поддерживает интервал между символами, как в pyautogui.write(text, interval=0.05).
        """
        write_text(text, interval=interval)

    # PyAutoGUI алиасы
    type = write
    typewrite = write

    @staticmethod
    def press(key: str, presses: int = 1, interval: float = 0.0, duration: float = 0.02, use_vk: bool = False):
        """Нажимает и отпускает клавишу (полный клик, аналог pyautogui.press).

        Args:
            key: Имя клавиши (например: 'w', 'f1', 'enter', 'space', 'esc').
            presses: Количество нажатий.
            interval: Пауза между повторными нажатиями в секундах.
            duration: Длительность удержания клавиши перед отпусканием (по умолчанию 0.02 с).
            use_vk: Передавать также Virtual-Key (полезно для игр на базе GTA/CRMP).
        """
        for i in range(presses):
            key_tap(key, hold_duration=duration, use_vk=use_vk)
            if i < presses - 1 and interval > 0:
                Time.sleep(interval)

    @staticmethod
    def key_down(key: str, use_vk: bool = False):
        """Зажимает клавишу (аналог pyautogui.keyDown)."""
        _native_key_down(key, use_vk=use_vk)

    # PyAutoGUI алиасы
    keyDown = key_down
    hold = key_down

    @staticmethod
    def key_up(key: str, use_vk: bool = False):
        """Отпускает зажатую клавишу (аналог pyautogui.keyUp)."""
        _native_key_up(key, use_vk=use_vk)

    # PyAutoGUI алиасы
    keyUp = key_up
    release = key_up

    @classmethod
    def release_all(cls, *keys: str, use_vk: bool = False):
        """Отпускает переданные клавиши."""
        for k in keys:
            cls.key_up(k, use_vk=use_vk)

    @staticmethod
    def tap(key: str, delay: float | None = None, duration: float = 0.02, use_vk: bool = False):
        """Нажимает и отпускает клавишу (алиас к press для совместимости)."""
        key_tap(key, hold_duration=duration, use_vk=use_vk)
        if delay is not None:
            Time.sleep(delay)

    @staticmethod
    def is_pressed(key: str) -> bool:
        """Проверяет, нажата ли клавиша прямо сейчас (глобально поверх любых окон)."""
        return is_key_pressed(key)

    @staticmethod
    def hotkey(*keys: str, delay: float | None = None):
        """Выполняет комбинацию клавиш (например: 'ctrl', 'c' или 'alt', 'tab')."""
        key_hotkey(*keys, hold_duration=0.02)
        if delay is not None:
            Time.sleep(delay)
