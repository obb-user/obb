"""
obb - High-Performance Python Bot & Automation Library.
High-precision screen capture, computer vision, native input and structured bot framework.
"""

__version__ = "1.0.1"

from .bot import Bot, background, every
from .games import Game
from .geometry import Color, Point, Point3D, Region
from .keyboard import Keyboard
from .mouse import Mouse
from .overlay import Overlay
from .screen import Match, Screen
from .time import Time
from .utils import config, get_config, log
from .window import Window

__all__ = [
    "Bot",
    "Color",
    "Game",
    "Keyboard",
    "Match",
    "Mouse",
    "Overlay",
    "Point",
    "Point3D",
    "Region",
    "Screen",
    "Time",
    "Window",
    "__version__",
    "background",
    "config",
    "every",
    "get_config",
    "log",
]
