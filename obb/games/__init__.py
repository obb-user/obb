from typing import Optional

from obb.games.base import BaseGame, BaseMemory
from obb.games.gta5 import Camera, GTA5, Player, Vehicle, World, WorldObject


class _GameRegistry:
    """
    Unified game integrations facade for obb.
    Allows accessing games via:
      Game.gta5.pos_x
      Game.GTA5.player.health
    """

    def __init__(self):
        self._gta5: Optional[GTA5] = None

    @property
    def gta5(self) -> GTA5:
        """Access the GTA V / FiveM / Region MP instance."""
        if self._gta5 is None:
            self._gta5 = GTA5()
        return self._gta5

    @property
    def GTA5(self) -> GTA5:
        """Alias for gta5."""
        return self.gta5

    def reset(self) -> None:
        """Disconnects and resets game instances."""
        if self._gta5 is not None:
            self._gta5.disconnect()
            self._gta5 = None


Game = _GameRegistry()

__all__ = ["BaseGame", "BaseMemory", "Camera", "GTA5", "Game", "Player", "Vehicle", "World", "WorldObject"]
