import math
import struct
import unittest

from obb.games.base import BaseMemory
from obb.games.gta5 import GTA5
from obb.games.gta5.camera import Camera
from obb.games.gta5.memory import GtaMemory, VIEW_MATRIX_DIRECT_OFFSET
from obb.games.gta5.player import Player


class MockCameraMemory(BaseMemory):
    """In-memory mock supporting large addresses for ViewMatrix direct offset tests."""

    def __init__(self):
        self._pages = {}

    def write_bytes(self, addr: int, data: bytes):
        for i, b in enumerate(data):
            self._pages[addr + i] = b

    def write_u64(self, addr: int, val: int):
        self.write_bytes(addr, struct.pack("<Q", val))

    def write_float(self, addr: int, val: float):
        self.write_bytes(addr, struct.pack("<f", val))

    def write_vec3(self, addr: int, x: float, y: float, z: float):
        self.write_bytes(addr, struct.pack("<fff", x, y, z))

    def write_matrix(self, addr: int, floats: list[float]):
        assert len(floats) == 16
        self.write_bytes(addr, struct.pack("<16f", *floats))

    def read_bytes(self, addr: int, size: int):
        out = bytearray(size)
        for i in range(size):
            out[i] = self._pages.get(addr + i, 0)
        return bytes(out)


def _make_matrix(fx: float, fy: float, fz: float, w_offset: float = 0.0) -> list[float]:
    m = [0.0] * 16
    m[3] = fx
    m[7] = fy
    m[11] = fz
    m[15] = w_offset
    return m


class TestGta5Camera(unittest.TestCase):
    def setUp(self):
        self.mock_mem = MockCameraMemory()
        self.gta_mem = GtaMemory(memory_backend=self.mock_mem)

        self.world_ptr_addr = 0x11000
        self.world_struct_addr = 0x20000
        self.local_ped_addr = 0x30000
        self.nav_addr = 0x40000
        self.view_matrix_addr = 0x50000

        self.mock_mem.write_u64(self.world_ptr_addr, self.world_struct_addr)
        self.mock_mem.write_u64(self.world_struct_addr + 0x08, self.local_ped_addr)
        self.mock_mem.write_vec3(self.local_ped_addr + 0x90, 10.0, 20.0, 30.0)
        self.mock_mem.write_u64(self.local_ped_addr + 0x30, self.nav_addr)
        # Player body faces North (0 deg)
        self.mock_mem.write_float(self.nav_addr + 0x30, 0.0)
        self.mock_mem.write_float(self.nav_addr + 0x34, 1.0)

        self.gta_mem.base_addr = 0x10000
        self.gta_mem.mod_size = 0x10000
        self.gta_mem.world_ptr = self.world_ptr_addr
        self.gta_mem.view_matrix_ptr = self.view_matrix_addr

        self.gta = GTA5(memory_backend=self.mock_mem)
        self.gta._memory = self.gta_mem
        self.gta._player = Player(self.gta_mem)
        self.gta._camera = Camera(self.gta_mem)

    def test_camera_directions_and_compass(self):
        # North: (0, 1, 0) -> 0 deg
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(0.0, 1.0, 0.0))
        self.assertTrue(self.gta.camera.exists)
        self.assertAlmostEqual(self.gta.camera.heading, 0.0, places=3)
        self.assertAlmostEqual(self.gta.camera.yaw, 0.0, places=3)
        self.assertEqual(self.gta.camera.compass, "N")

        # West: (-1, 0, 0) -> 90 deg
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(-1.0, 0.0, 0.0))
        self.assertAlmostEqual(self.gta.camera.heading, 90.0, places=3)
        self.assertEqual(self.gta.camera.compass, "W")

        # South: (0, -1, 0) -> 180 deg
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(0.0, -1.0, 0.0))
        self.assertAlmostEqual(self.gta.camera.heading, 180.0, places=3)
        self.assertEqual(self.gta.camera.compass, "S")

        # East: (1, 0, 0) -> 270 deg
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(1.0, 0.0, 0.0))
        self.assertAlmostEqual(self.gta.camera.heading, 270.0, places=3)
        self.assertEqual(self.gta.camera.compass, "E")

        # North-East: (1, 1, 0) -> 315 deg
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(1.0, 1.0, 0.0))
        self.assertAlmostEqual(self.gta.camera.heading, 315.0, places=3)
        self.assertEqual(self.gta.camera.compass, "NE")

    def test_camera_independent_from_player_heading(self):
        # Player body faces North (0 deg), camera looks South-East (225 deg)
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(1.0, -1.0, 0.0))
        self.assertAlmostEqual(self.gta.player.heading, 0.0, places=3)
        self.assertEqual(self.gta.player.compass, "N")
        self.assertAlmostEqual(self.gta.camera.heading, 225.0, places=3)
        self.assertEqual(self.gta.camera.compass, "SE")

    def test_camera_pitch_and_normalization(self):
        # Looking 45 deg up with non-unit matrix scale (0, 2, 2)
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(0.0, 2.0, 2.0))
        fx, fy, fz = self.gta.camera.forward
        self.assertAlmostEqual(math.sqrt(fx * fx + fy * fy + fz * fz), 1.0, places=5)
        self.assertAlmostEqual(fx, 0.0, places=5)
        self.assertAlmostEqual(fy, math.sqrt(0.5), places=5)
        self.assertAlmostEqual(fz, math.sqrt(0.5), places=5)

        heading, pitch = self.gta.camera.angles
        self.assertAlmostEqual(heading, 0.0, places=3)
        self.assertAlmostEqual(pitch, 45.0, places=3)
        self.assertAlmostEqual(self.gta.camera.pitch, 45.0, places=3)

        # Looking 30 deg down
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(0.0, math.cos(math.radians(30)), -math.sin(math.radians(30))))
        self.assertAlmostEqual(self.gta.camera.pitch, -30.0, places=3)

    def test_camera_offline_and_invalid_matrix(self):
        # Zeroed matrix
        self.mock_mem.write_matrix(self.view_matrix_addr, [0.0] * 16)
        self.assertFalse(self.gta.camera.exists)
        self.assertEqual(self.gta.camera.forward, (0.0, 0.0, 0.0))
        self.assertEqual(self.gta.camera.heading, 0.0)
        self.assertEqual(self.gta.camera.pitch, 0.0)
        self.assertEqual(repr(self.gta.camera), "Camera(offline)")

        # NaN matrix
        self.mock_mem.write_matrix(self.view_matrix_addr, _make_matrix(float("nan"), 1.0, 0.0))
        self.assertFalse(self.gta.camera.exists)
        self.assertEqual(self.gta.camera.forward, (0.0, 0.0, 0.0))

        # No view_matrix_ptr and disconnected
        self.gta_mem.world_ptr = None
        self.gta_mem.view_matrix_ptr = None
        self.assertFalse(self.gta.camera.exists)
        self.assertEqual(self.gta.camera.address, 0)

    def test_view_matrix_signature_scan(self):
        mem = MockCameraMemory()
        gta_mem = GtaMemory(memory_backend=mem)
        gta_mem.base_addr = 0x10000
        gta_mem.mod_size = 0x1000

        # Pattern: \x48\x8D\x45 <byte> \x48\x8D\x0D <disp32> \x45\x8A
        # At offset 2: instr_start = 0x10006, instr_end (rip) = 0x1000D
        code = (
            b"\x90\x90"
            b"\x48\x8D\x45\x10"
            b"\x48\x8D\x0D" + struct.pack("<i", 0x3000) +
            b"\x45\x8A"
        )
        mem.write_bytes(0x10000, code)

        found = gta_mem.scan_view_matrix()
        self.assertEqual(found, 0x1000D + 0x3000)

    def test_view_matrix_direct_offset_validation(self):
        # Direct offset candidate = base_addr + VIEW_MATRIX_DIRECT_OFFSET
        candidate = self.gta_mem.base_addr + VIEW_MATRIX_DIRECT_OFFSET
        # Player is at (10, 20, 30); forward = (0, 1, 0), w_offset = -10.0 -> w = 20 - 10 = 10.0 (valid: 0.1 < 10.0 < 200.0)
        self.mock_mem.write_matrix(candidate, _make_matrix(0.0, 1.0, 0.0, w_offset=-10.0))

        found = self.gta_mem.scan_view_matrix()
        self.assertEqual(found, candidate)

        # Now make direct candidate fail validation (w = -50.0, behind camera) -> should fall back to signature scan
        self.mock_mem.write_matrix(candidate, _make_matrix(0.0, 1.0, 0.0, w_offset=-50.0))
        sig_code = (
            b"\x48\x8D\x45\x20"
            b"\x48\x8D\x0D" + struct.pack("<i", 0x1234) +
            b"\x45\x8A"
        )
        self.mock_mem.write_bytes(self.gta_mem.base_addr, sig_code)

        found_sig = self.gta_mem.scan_view_matrix()
        self.assertEqual(found_sig, self.gta_mem.base_addr + 11 + 0x1234)


if __name__ == "__main__":
    unittest.main()
