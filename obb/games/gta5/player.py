import math
from typing import Optional, Tuple

from obb.games.gta5.memory import GtaMemory
from obb.geometry import Point3D


def _calc_compass(deg: float) -> str:
    """Calculates compass heading for GTA V orientation."""
    dirs = ["N", "NW", "W", "SW", "S", "SE", "E", "NE"]
    return dirs[int((deg + 22.5) // 45) % 8]


def _calc_heading(fx: float, fy: float) -> float:
    """Converts a 2D forward vector (fx, fy) to GTA V heading in degrees [0.0, 360.0)."""
    if abs(fx) < 1e-9 and abs(fy) < 1e-9:
        return 0.0
    deg = math.degrees(math.atan2(-fx, fy))
    res = deg % 360.0
    return 0.0 if res >= 360.0 or abs(res) < 1e-9 else res


def _read_heading(mem, entity_addr: int) -> float:
    """Reads heading angle in degrees (0.0 to 360.0) from CNavigation."""
    nav_val = mem.read_u64(entity_addr + 0x30)
    if not nav_val:
        return 0.0
    matrix_bytes = mem.read_bytes(nav_val + 0x30, 8)
    if not matrix_bytes or len(matrix_bytes) < 8:
        return 0.0
    import struct
    fx, fy = struct.unpack("<ff", matrix_bytes)
    return _calc_heading(fx, fy)


class Vehicle:
    """
    Represents the vehicle currently occupied by the player (CVehicle).
    """

    def __init__(self, address: int, memory: GtaMemory):
        self.address = address
        self.memory = memory

    @property
    def pos(self) -> Point3D:
        x, y, z = self.memory.mem.read_vec3(self.address + 0x90)
        return Point3D(x, y, z)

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
    def heading(self) -> float:
        return _read_heading(self.memory.mem, self.address)

    @property
    def compass(self) -> str:
        return _calc_compass(self.heading)

    @property
    def velocity(self) -> Tuple[float, float, float]:
        return self.memory.mem.read_vec3(self.address + 0x7E0)

    @property
    def speed(self) -> float:
        """Speed in meters per second (m/s)."""
        vx, vy, vz = self.velocity
        return float(math.sqrt(vx * vx + vy * vy + vz * vz))

    @property
    def speed_kmh(self) -> float:
        """Speed in kilometers per hour (km/h)."""
        return self.speed * 3.6

    @property
    def body_health(self) -> float:
        """Vehicle body health (0.0 to 1000.0)."""
        return self.memory.mem.read_float(self.address + 0x280)

    @property
    def engine_health(self) -> float:
        """Vehicle engine health (0.0 to 1000.0)."""
        val = self.memory.mem.read_float(self.address + 0x840)
        if val <= 0.0:
            val = self.memory.mem.read_float(self.address + 0x908)
        return val

    @property
    def petrol_tank_health(self) -> float:
        """Vehicle petrol/fuel tank health (0.0 to 1000.0)."""
        return self.memory.mem.read_float(self.address + 0x844)

    def __repr__(self) -> str:
        return (
            f"Vehicle(pos={self.pos}, heading={self.heading:.1f}°, "
            f"speed={self.speed_kmh:.1f} km/h, body_hp={self.body_health:.0f}, engine_hp={self.engine_health:.0f})"
        )


class Player:
    """
    High-level representation of LocalPlayer (CPed) in GTA V / FiveM / Region MP.
    Provides real-time properties for coordinates, health, speed, and vehicle state.
    """

    def __init__(self, memory: GtaMemory):
        self.memory = memory

    @property
    def address(self) -> int:
        """Base memory address of LocalPlayer (CPed). 0 if not available."""
        return self.memory.get_local_ped()

    @property
    def exists(self) -> bool:
        """Returns True if LocalPlayer is valid in game memory."""
        return self.address > 0x10000

    def _get_target_entity(self) -> int:
        """Returns vehicle address if inside a vehicle, otherwise ped address."""
        ped = self.address
        if not ped:
            return 0
        veh = self._get_vehicle_ptr()
        return veh if veh > 0x10000 else ped

    def _get_vehicle_ptr(self) -> int:
        ped = self.address
        if not ped:
            return 0
        return self.memory.mem.read_u64(ped + 0xD10)

    # ─── Position & Direction ───

    @property
    def pos(self) -> Point3D:
        """Current 3D world position (Point3D(x, y, z))."""
        target = self._get_target_entity()
        if not target:
            return Point3D(0.0, 0.0, 0.0)
        x, y, z = self.memory.mem.read_vec3(target + 0x90)
        return Point3D(x, y, z)

    @property
    def x(self) -> float:
        return self.pos.x

    @property
    def y(self) -> float:
        return self.pos.y

    @property
    def z(self) -> float:
        return self.pos.z

    # Aliases
    @property
    def pos_x(self) -> float:
        return self.x

    @property
    def pos_y(self) -> float:
        return self.y

    @property
    def pos_z(self) -> float:
        return self.z

    @property
    def ped_pos(self) -> Point3D:
        """Direct 3D position of LocalPlayer CPed (ignoring last vehicle pointer at +0xD10)."""
        ped = self.address
        if not ped:
            return Point3D(0.0, 0.0, 0.0)
        x, y, z = self.memory.mem.read_vec3(ped + 0x90)
        return Point3D(x, y, z)

    @property
    def heading(self) -> float:
        """Current heading in degrees (0.0 to 360.0)."""
        target = self._get_target_entity()
        if not target:
            return 0.0
        return _read_heading(self.memory.mem, target)

    @property
    def ped_heading(self) -> float:
        """Direct heading of LocalPlayer CPed in degrees [0.0, 360.0) (ignoring +0xD10)."""
        ped = self.address
        if not ped:
            return 0.0
        return _read_heading(self.memory.mem, ped)

    @property
    def compass(self) -> str:
        """Compass direction (N, NE, E, SE, S, SW, W, NW)."""
        return _calc_compass(self.heading)

    # ─── Speed & Velocity ───

    @property
    def velocity(self) -> Tuple[float, float, float]:
        """Physical velocity vector (vx, vy, vz)."""
        target = self._get_target_entity()
        if not target:
            return (0.0, 0.0, 0.0)
        return self.memory.mem.read_vec3(target + 0x7E0)

    @property
    def speed(self) -> float:
        """Current speed in meters per second (m/s)."""
        vx, vy, vz = self.velocity
        return float(math.sqrt(vx * vx + vy * vy + vz * vz))

    @property
    def speed_kmh(self) -> float:
        """Current speed in kilometers per hour (km/h)."""
        return self.speed * 3.6

    # ─── Health & Vital Stats ───

    @property
    def health(self) -> float:
        """Current health value (in GTA V, 100.0 is dead, 200.0 is max HP)."""
        ped = self.address
        if not ped:
            return 0.0
        return self.memory.mem.read_float(ped + 0x280)

    @property
    def max_health(self) -> float:
        """Maximum health value (usually 200.0)."""
        ped = self.address
        if not ped:
            return 200.0
        val = self.memory.mem.read_float(ped + 0x2A0)
        return val if val > 0.0 else 200.0

    @property
    def health_percent(self) -> float:
        """Normalized health percentage (0.0% to 100.0%)."""
        hp = self.health
        max_hp = self.max_health
        if max_hp <= 100.0:
            return max(0.0, min(100.0, hp))
        # In GTA engine: [100.0, 200.0] -> [0%, 100%]
        pct = (hp - 100.0) / (max_hp - 100.0) * 100.0
        return max(0.0, min(100.0, pct))

    @property
    def armor(self) -> float:
        """Current armor value (0.0 to 100.0)."""
        ped = self.address
        if not ped:
            return 0.0
        val = self.memory.mem.read_float(ped + 0x14E0)
        if val <= 0.0:
            val = self.memory.mem.read_float(ped + 0x1530)
        if val <= 0.0:
            val = self.memory.mem.read_float(ped + 0x14B8)
        return max(0.0, val)

    @property
    def stamina(self) -> float:
        """Sprint stamina value (0.0 to 100.0)."""
        ped = self.address
        if not ped:
            return 0.0
        player_info = self.memory.mem.read_u64(ped + 0x10C8)
        if not player_info:
            player_info = self.memory.mem.read_u64(ped + 0x10A8)
        if player_info:
            return self.memory.mem.read_float(player_info + 0x84)
        return 100.0

    @property
    def is_alive(self) -> bool:
        """True if player is alive (health > 100.0)."""
        return self.health > 100.0

    @property
    def is_dead(self) -> bool:
        """True if player is dead or incapacitated."""
        return not self.is_alive

    # ─── Vehicle State ───

    @property
    def in_vehicle(self) -> bool:
        """True if player is inside a vehicle."""
        return self._get_vehicle_ptr() > 0x10000

    @property
    def vehicle(self) -> Optional[Vehicle]:
        """Returns Vehicle instance if player is in vehicle, else None."""
        veh_ptr = self._get_vehicle_ptr()
        if veh_ptr > 0x10000:
            return Vehicle(veh_ptr, self.memory)
        return None

    def __repr__(self) -> str:
        if not self.exists:
            return "Player(offline)"
        return (
            f"Player(pos={self.pos}, heading={self.heading:.1f}° [{self.compass}], "
            f"hp={self.health:.0f} ({self.health_percent:.0f}%), armor={self.armor:.0f}, "
            f"in_vehicle={self.in_vehicle})"
        )
