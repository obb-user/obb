import math
import struct
import unittest

from obb import Game, Point3D
from obb.games.base import BaseMemory
from obb.games.gta5 import GTA5
from obb.games.gta5.memory import GtaMemory
from obb.games.gta5.player import Player, Vehicle, _calc_compass


class MockMemory(BaseMemory):
    """In-memory simulated process memory for deterministic unit testing."""

    def __init__(self):
        self._memory = bytearray(0x200000)  # 2MB virtual address space
        self.base_addr = 0x10000

    def write_bytes(self, addr: int, data: bytes):
        offset = addr - self.base_addr
        self._memory[offset: offset + len(data)] = data

    def write_u64(self, addr: int, val: int):
        self.write_bytes(addr, struct.pack("<Q", val))

    def write_u32(self, addr: int, val: int):
        self.write_bytes(addr, struct.pack("<I", val))

    def write_i32(self, addr: int, val: int):
        self.write_bytes(addr, struct.pack("<i", val))

    def write_float(self, addr: int, val: float):
        self.write_bytes(addr, struct.pack("<f", val))

    def write_vec3(self, addr: int, x: float, y: float, z: float):
        self.write_bytes(addr, struct.pack("<fff", x, y, z))

    def read_bytes(self, addr: int, size: int):
        offset = addr - self.base_addr
        if offset < 0 or offset + size > len(self._memory):
            return None
        return bytes(self._memory[offset: offset + size])


class TestGeometryPoint3D(unittest.TestCase):
    def test_point3d_creation_and_tuple(self):
        pt = Point3D(10.5, -20.25, 30.0)
        self.assertEqual(pt.x, 10.5)
        self.assertEqual(pt.y, -20.25)
        self.assertEqual(pt.z, 30.0)
        self.assertEqual(pt.to_tuple(), (10.5, -20.25, 30.0))
        self.assertEqual(list(pt), [10.5, -20.25, 30.0])

    def test_point3d_offset(self):
        pt = Point3D(1.0, 2.0, 3.0)
        shifted = pt.offset(10.0, -2.0, 5.0)
        self.assertEqual(shifted, Point3D(11.0, 0.0, 8.0))

    def test_point3d_distances(self):
        p1 = Point3D(0.0, 0.0, 0.0)
        p2 = Point3D(3.0, 4.0, 12.0)
        # 3D: sqrt(3^2 + 4^2 + 12^2) = sqrt(9 + 16 + 144) = sqrt(169) = 13.0
        self.assertAlmostEqual(p1.distance_to(p2), 13.0)
        # 2D: sqrt(3^2 + 4^2) = 5.0
        self.assertAlmostEqual(p1.distance_2d_to(p2), 5.0)


class TestGta5PlayerAndMemory(unittest.TestCase):
    def setUp(self):
        self.mock_mem = MockMemory()
        self.gta_mem = GtaMemory(memory_backend=self.mock_mem)

        # Setup mock memory layout:
        # Base module: 0x10000
        # WorldPtr at 0x11000 -> points to WorldStruct at 0x20000
        # WorldStruct + 0x08 -> points to LocalPlayer at 0x30000
        self.world_ptr_addr = 0x11000
        self.world_struct_addr = 0x20000
        self.local_ped_addr = 0x30000
        self.nav_addr = 0x40000
        self.player_info_addr = 0x50000
        self.vehicle_addr = 0x60000

        self.mock_mem.write_u64(self.world_ptr_addr, self.world_struct_addr)
        self.mock_mem.write_u64(self.world_struct_addr + 0x08, self.local_ped_addr)

        # LocalPlayer setup:
        # Pos at +0x90
        self.mock_mem.write_vec3(self.local_ped_addr + 0x90, 125.5, -1500.25, 25.0)
        # Nav at +0x30
        self.mock_mem.write_u64(self.local_ped_addr + 0x30, self.nav_addr)
        # Nav Matrix at +0x30: Forward vector (fx, fy)
        # Let's point North: heading 0 -> fx = 0, fy = 1 -> atan2(-0, 1) = 0
        self.mock_mem.write_float(self.nav_addr + 0x30, 0.0)
        self.mock_mem.write_float(self.nav_addr + 0x34, 1.0)

        # Velocity at +0x7E0
        self.mock_mem.write_vec3(self.local_ped_addr + 0x7E0, 3.0, 4.0, 0.0)  # speed = 5.0 m/s = 18.0 km/h

        # Health at +0x280 (175.0 -> 75%), MaxHealth at +0x2A0 (200.0)
        self.mock_mem.write_float(self.local_ped_addr + 0x280, 175.0)
        self.mock_mem.write_float(self.local_ped_addr + 0x2A0, 200.0)
        # Armor at +0x14E0
        self.mock_mem.write_float(self.local_ped_addr + 0x14E0, 50.0)
        # CPlayerInfo at +0x10C8
        self.mock_mem.write_u64(self.local_ped_addr + 0x10C8, self.player_info_addr)
        # Stamina at +0x84
        self.mock_mem.write_float(self.player_info_addr + 0x84, 85.0)
        # Vehicle at +0xD10 (initially 0, on foot)
        self.mock_mem.write_u64(self.local_ped_addr + 0xD10, 0)

        self.gta_mem.world_ptr = self.world_ptr_addr
        self.gta_mem.base_addr = 0x10000
        self.gta_mem.mod_size = 0x100000

        self.gta = GTA5(memory_backend=self.mock_mem)
        self.gta._memory = self.gta_mem
        self.gta._player = Player(self.gta_mem)

    def test_player_on_foot_telemetry(self):
        player = self.gta.player
        self.assertTrue(player.exists)
        self.assertEqual(player.address, self.local_ped_addr)

        # Coordinates
        self.assertAlmostEqual(player.x, 125.5)
        self.assertAlmostEqual(player.y, -1500.25)
        self.assertAlmostEqual(player.z, 25.0)
        self.assertEqual(player.pos, Point3D(125.5, -1500.25, 25.0))
        self.assertAlmostEqual(player.pos_x, 125.5)
        self.assertAlmostEqual(player.pos_y, -1500.25)
        self.assertAlmostEqual(player.pos_z, 25.0)

        # Heading and Compass
        self.assertAlmostEqual(player.heading, 0.0, places=1)
        self.assertEqual(player.compass, "N")

        # Speed
        self.assertAlmostEqual(player.speed, 5.0)
        self.assertAlmostEqual(player.speed_kmh, 18.0)

        # Health, Armor, Stamina
        self.assertAlmostEqual(player.health, 175.0)
        self.assertAlmostEqual(player.max_health, 200.0)
        self.assertAlmostEqual(player.health_percent, 75.0)
        self.assertAlmostEqual(player.armor, 50.0)
        self.assertAlmostEqual(player.stamina, 85.0)
        self.assertTrue(player.is_alive)
        self.assertFalse(player.is_dead)

        # Vehicle state
        self.assertFalse(player.in_vehicle)
        self.assertIsNone(player.vehicle)

    def test_compass_directions(self):
        # In GTA V, heading increases counter-clockwise (0=N, 90=W, 180=S, 270=E):
        # West: fx = -1, fy = 0 -> atan2(1, 0) = 90 deg -> W
        self.mock_mem.write_float(self.nav_addr + 0x30, -1.0)
        self.mock_mem.write_float(self.nav_addr + 0x34, 0.0)
        self.assertAlmostEqual(self.gta.player.heading, 90.0, places=1)
        self.assertEqual(self.gta.player.compass, "W")

        # South: fx = 0, fy = -1 -> atan2(0, -1) = 180 deg -> S
        self.mock_mem.write_float(self.nav_addr + 0x30, 0.0)
        self.mock_mem.write_float(self.nav_addr + 0x34, -1.0)
        self.assertAlmostEqual(self.gta.player.heading, 180.0, places=1)
        self.assertEqual(self.gta.player.compass, "S")

        # East: fx = 1, fy = 0 -> atan2(-1, 0) = -90 -> 270 deg -> E
        self.mock_mem.write_float(self.nav_addr + 0x30, 1.0)
        self.mock_mem.write_float(self.nav_addr + 0x34, 0.0)
        self.assertAlmostEqual(self.gta.player.heading, 270.0, places=1)
        self.assertEqual(self.gta.player.compass, "E")

    def test_player_dead_state(self):
        # In GTA V, health <= 100.0 is dead
        self.mock_mem.write_float(self.local_ped_addr + 0x280, 100.0)
        player = self.gta.player
        self.assertFalse(player.is_alive)
        self.assertTrue(player.is_dead)
        self.assertAlmostEqual(player.health_percent, 0.0)

    def test_player_in_vehicle_telemetry(self):
        # Put player inside vehicle
        self.mock_mem.write_u64(self.local_ped_addr + 0xD10, self.vehicle_addr)

        # Setup vehicle memory:
        # Vehicle pos at +0x90
        self.mock_mem.write_vec3(self.vehicle_addr + 0x90, 500.0, 700.0, 15.0)
        # Vehicle nav at +0x30
        veh_nav = 0x70000
        self.mock_mem.write_u64(self.vehicle_addr + 0x30, veh_nav)
        self.mock_mem.write_float(veh_nav + 0x30, -1.0)
        self.mock_mem.write_float(veh_nav + 0x34, 0.0)  # West (90 deg)

        # Vehicle velocity at +0x7E0 (speed = 20 m/s = 72 km/h)
        self.mock_mem.write_vec3(self.vehicle_addr + 0x7E0, 20.0, 0.0, 0.0)

        # Vehicle Healths
        self.mock_mem.write_float(self.vehicle_addr + 0x280, 950.0)  # Body HP
        self.mock_mem.write_float(self.vehicle_addr + 0x840, 890.0)  # Engine HP
        self.mock_mem.write_float(self.vehicle_addr + 0x844, 999.0)  # Petrol HP

        player = self.gta.player
        self.assertTrue(player.in_vehicle)
        self.assertIsNotNone(player.vehicle)

        # When in vehicle, player position and heading reflect vehicle
        self.assertEqual(player.pos, Point3D(500.0, 700.0, 15.0))
        self.assertAlmostEqual(player.heading, 90.0, places=1)
        self.assertEqual(player.compass, "W")
        self.assertAlmostEqual(player.speed_kmh, 72.0)

        # Vehicle object direct properties
        veh = player.vehicle
        self.assertEqual(veh.address, self.vehicle_addr)
        self.assertAlmostEqual(veh.body_health, 950.0)
        self.assertAlmostEqual(veh.engine_health, 890.0)
        self.assertAlmostEqual(veh.petrol_tank_health, 999.0)
        self.assertAlmostEqual(veh.speed_kmh, 72.0)

    def test_gta5_facade_shortcuts(self):
        # Test direct Game.GTA5.pos_x properties
        self.assertAlmostEqual(self.gta.pos_x, 125.5)
        self.assertAlmostEqual(self.gta.pos_y, -1500.25)
        self.assertAlmostEqual(self.gta.pos_z, 25.0)
        self.assertEqual(self.gta.pos, Point3D(125.5, -1500.25, 25.0))
        self.assertAlmostEqual(self.gta.heading, 0.0, places=1)
        self.assertEqual(self.gta.compass, "N")
        self.assertAlmostEqual(self.gta.health, 175.0)
        self.assertAlmostEqual(self.gta.armor, 50.0)
        self.assertFalse(self.gta.in_vehicle)


class TestSignaturePatternScanning(unittest.TestCase):
    def test_world_pattern_scan(self):
        mock_mem = MockMemory()
        gta_mem = GtaMemory(memory_backend=mock_mem)
        gta_mem.base_addr = 0x10000
        gta_mem.mod_size = 0x1000

        # Pattern 1:
        # \x48\x8B\x05 (disp) \x33\xD2\x48\x8B\x40\x08\x8A\xCA\x48\x85\xC0\x74\x16\x48\x8B
        code = (
            b"\x90\x90"  # 2 nop bytes at 0x10000 -> instr starts at offset 2
            b"\x48\x8B\x05" + struct.pack("<i", 0x1234) +
            b"\x33\xD2\x48\x8B\x40\x08\x8A\xCA\x48\x85\xC0\x74\x16\x48\x8B"
        )
        mock_mem.write_bytes(0x10000, code)

        found = gta_mem.scan_world_ptr()
        # rip = base (0x10000) + pos (2) + instr_len (7) = 0x10009
        # world_ptr = rip + disp (0x1234) = 0x1123D
        expected = 0x10009 + 0x1234
        self.assertEqual(found, expected)


if __name__ == "__main__":
    unittest.main()
