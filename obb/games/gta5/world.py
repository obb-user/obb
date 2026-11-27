from dataclasses import dataclass
import math
import struct
from typing import Iterable, List, Optional, Set, Union

from obb.games.gta5.memory import GtaMemory
from obb.games.gta5.player import Player
from obb.geometry import Point3D


@dataclass(slots=True)
class WorldObject:
    """Represents an interactive object, prop, or pickup in the game world."""
    address: int
    model_hash: int
    pos: Point3D
    distance: float
    distance_3d: float
    tag: str = "OBJ"

    @property
    def x(self) -> float:
        return self.pos.x

    @property
    def y(self) -> float:
        return self.pos.y

    @property
    def z(self) -> float:
        return self.pos.z

    @property
    def model_hash_hex(self) -> str:
        """Hex representation of model hash, e.g. '0x3E4EB3E5'."""
        return f"0x{self.model_hash:08X}"

    def __repr__(self) -> str:
        return (
            f"WorldObject(tag='{self.tag}', hash={self.model_hash_hex}, "
            f"dist={self.distance:.1f}m, pos={self.pos})"
        )


def _normalize_hashes(hashes: Optional[Union[int, str, Iterable[Union[int, str]]]]) -> Optional[Set[int]]:
    """Converts int / hex string / iterable into a set of integer hashes."""
    if hashes is None:
        return None
    if isinstance(hashes, (int, str)):
        hashes = [hashes]

    result = set()
    for h in hashes:
        if isinstance(h, int):
            result.add(h & 0xFFFFFFFF)
        elif isinstance(h, str):
            clean = h.strip()
            val = int(clean, 16 if clean.lower().startswith("0x") else 10)
            result.add(val & 0xFFFFFFFF)
    return result


class World:
    """
    Scans and manages game world entities (ObjectPool and PickupPool)
    via GTA V ReplayInterface.
    """

    def __init__(self, memory: GtaMemory, player: Player):
        self.memory = memory
        self.player = player

    def _scan_pool(
        self,
        iface_ptr: int,
        list_offset: int,
        max_offset: int,
        tag: str,
        radius: Optional[float] = None,
        target_hashes: Optional[Set[int]] = None,
    ) -> List[WorldObject]:
        """Internal helper to scan an entity interface pool."""
        if not iface_ptr or iface_ptr < 0x10000:
            return []

        item_list = self.memory.mem.read_u64(iface_ptr + list_offset)
        max_items = self.memory.mem.read_i32(iface_ptr + max_offset)

        if not item_list or max_items <= 0 or max_items > 10000:
            return []

        limit = min(max_items, 4000)
        ped_pos = self.player.ped_pos
        px, py, pz = ped_pos.x, ped_pos.y, ped_pos.z

        # Read array buffer (up to limit * 16 to cover both 8-byte and 16-byte steps)
        buf_size = limit * 16
        raw_bytes = self.memory.mem.read_bytes(item_list, buf_size)
        if not raw_bytes:
            return []

        results: List[WorldObject] = []
        seen_ptrs: Set[int] = set()

        for offset in range(0, len(raw_bytes) - 7, 8):
            ptr = struct.unpack("<Q", raw_bytes[offset: offset + 8])[0]
            if not ptr or ptr < 0x10000 or ptr in seen_ptrs:
                continue

            # Read entity coordinates at ptr + 0x90
            ox, oy, oz = self.memory.mem.read_vec3(ptr + 0x90)
            if (ox == 0.0 and oy == 0.0) or abs(ox) > 20000.0 or abs(oy) > 20000.0 or abs(oz) > 10000.0:
                continue

            dx = ox - px
            dy = oy - py
            dist_2d = math.hypot(dx, dy)

            if radius is not None and dist_2d > radius:
                continue

            # Model info pointer at ptr + 0x20 -> hash at +0x18
            model_info = self.memory.mem.read_u64(ptr + 0x20)
            model_hash = self.memory.mem.read_u32(model_info + 0x18) if model_info > 0x10000 else 0

            if target_hashes and model_hash not in target_hashes:
                continue

            seen_ptrs.add(ptr)
            dist_3d = math.hypot(dist_2d, oz - pz)

            results.append(
                WorldObject(
                    address=ptr,
                    model_hash=model_hash,
                    pos=Point3D(ox, oy, oz),
                    distance=dist_2d,
                    distance_3d=dist_3d,
                    tag=tag,
                )
            )

        results.sort(key=lambda obj: obj.distance)
        return results

    def get_objects(
        self,
        radius: Optional[float] = None,
        hashes: Optional[Union[int, str, Iterable[Union[int, str]]]] = None,
    ) -> List[WorldObject]:
        """
        Scans ObjectPool for props, mushrooms, collectables and foliage.
        Returns list of WorldObject sorted by 2D distance to player.
        """
        obj_iface = self.memory.get_object_interface()
        target_hashes = _normalize_hashes(hashes)
        return self._scan_pool(
            iface_ptr=obj_iface,
            list_offset=0x158,
            max_offset=0x160,
            tag="OBJ",
            radius=radius,
            target_hashes=target_hashes,
        )

    def get_pickups(
        self,
        radius: Optional[float] = None,
        hashes: Optional[Union[int, str, Iterable[Union[int, str]]]] = None,
    ) -> List[WorldObject]:
        """
        Scans PickupPool for dropped weapons, money, items, and medkits.
        Returns list of WorldObject sorted by 2D distance to player.
        """
        pck_iface = self.memory.get_pickup_interface()
        target_hashes = _normalize_hashes(hashes)
        return self._scan_pool(
            iface_ptr=pck_iface,
            list_offset=0x100,
            max_offset=0x108,
            tag="PCK",
            radius=radius,
            target_hashes=target_hashes,
        )

    def get_all(
        self,
        radius: Optional[float] = None,
        hashes: Optional[Union[int, str, Iterable[Union[int, str]]]] = None,
    ) -> List[WorldObject]:
        """Scans both ObjectPool and PickupPool and returns combined list sorted by distance."""
        combined = self.get_objects(radius=radius, hashes=hashes) + self.get_pickups(radius=radius, hashes=hashes)
        combined.sort(key=lambda obj: obj.distance)
        return combined

    def find_nearest(
        self,
        hashes: Optional[Union[int, str, Iterable[Union[int, str]]]] = None,
        max_distance: Optional[float] = None,
    ) -> Optional[WorldObject]:
        """Finds the single closest object matching criteria, or None."""
        items = self.get_all(radius=max_distance, hashes=hashes)
        return items[0] if items else None
