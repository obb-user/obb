from typing import Optional

from obb.games.base import BaseGame
from obb.games.gta5.camera import Camera
from obb.games.gta5.memory import GtaMemory
from obb.games.gta5.player import Player, Vehicle
from obb.games.gta5.world import World, WorldObject
from obb.geometry import Point3D


class GTA5(BaseGame):
    """
    GTA V / FiveM / Region MP integration module for obb.
    Provides memory reading, player state telemetry, vehicle data, camera direction, and world object tracking.
    """

    def __init__(self, memory_backend=None):
        self._memory = GtaMemory(memory_backend=memory_backend)
        self._player = Player(self._memory)
        self._world = World(self._memory, self._player)
        self._camera = Camera(self._memory)

    @property
    def is_running(self) -> bool:
        """Returns True if the game is running and connected."""
        if not self._memory.is_connected:
            self.connect()
        return self._memory.is_connected

    @property
    def is_connected(self) -> bool:
        return self._memory.is_connected

    def connect(self) -> bool:
        """Attaches to the game process."""
        return self._memory.connect()

    def disconnect(self) -> None:
        """Detaches from the game process."""
        self._memory.disconnect()

    @property
    def player(self) -> Player:
        """Access to the LocalPlayer instance."""
        if not self._memory.is_connected:
            self.connect()
        return self._player

    @property
    def world(self) -> World:
        """Access to game world entities (ObjectPool, PickupPool)."""
        if not self._memory.is_connected:
            self.connect()
        return self._world

    @property
    def camera(self) -> Camera:
        """Access to active game camera orientation (heading, pitch, forward vector)."""
        if not self._memory.is_connected:
            self.connect()
        return self._camera

    @property
    def memory(self) -> GtaMemory:
        return self._memory

    # Direct ergonomic shortcuts: Game.GTA5.pos_x, etc.
    @property
    def pos(self) -> Point3D:
        return self.player.pos

    @property
    def pos_x(self) -> float:
        return self.player.x

    @property
    def pos_y(self) -> float:
        return self.player.y

    @property
    def pos_z(self) -> float:
        return self.player.z

    @property
    def heading(self) -> float:
        return self.player.heading

    @property
    def compass(self) -> str:
        return self.player.compass

    @property
    def health(self) -> float:
        return self.player.health

    @property
    def armor(self) -> float:
        return self.player.armor

    @property
    def in_vehicle(self) -> bool:
        return self.player.in_vehicle

    @property
    def vehicle(self) -> Optional[Vehicle]:
        return self.player.vehicle

    def __repr__(self) -> str:
        status = "Connected" if self._memory.is_connected else "Disconnected"
        return f"GTA5({status})"


__all__ = ["Camera", "GTA5", "GtaMemory", "Player", "Vehicle", "World", "WorldObject"]
