import struct
import unittest

from obb import Point3D
from obb.games.base import BaseMemory
from obb.games.gta5 import GTA5
from obb.games.gta5.memory import GtaMemory
from obb.games.gta5.player import Player
from obb.games.gta5.world import World, WorldObject, _normalize_hashes


class MockWorldMemory(BaseMemory):
    def __init__(self):
        self._memory = bytearray(0x200000)  # 2MB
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


class TestGta5World(unittest.TestCase):
    def setUp(self):
        self.mock_mem = MockWorldMemory()
        self.gta_mem = GtaMemory(memory_backend=self.mock_mem)

        # Base layout
        self.world_ptr_addr = 0x11000
        self.world_val_addr = 0x20000
        self.local_ped_addr = 0x25000

        self.mock_mem.write_u64(self.world_ptr_addr, self.world_val_addr)
        self.mock_mem.write_u64(self.world_val_addr + 0x08, self.local_ped_addr)

        # Player at (100.0, 200.0, 10.0)
        self.mock_mem.write_vec3(self.local_ped_addr + 0x90, 100.0, 200.0, 10.0)
        self.mock_mem.write_float(self.local_ped_addr + 0x280, 200.0)

        # ReplayInterface setup:
        self.replay_ptr_addr = 0x12000
        self.replay_val_addr = 0x30000
        self.mock_mem.write_u64(self.replay_ptr_addr, self.replay_val_addr)

        self.obj_iface_addr = 0x35000
        self.pck_iface_addr = 0x38000
        self.mock_mem.write_u64(self.replay_val_addr + 0x28, self.obj_iface_addr)
        self.mock_mem.write_u64(self.replay_val_addr + 0x20, self.pck_iface_addr)

        # ObjectPool setup:
        # list_ptr at +0x158, max_items at +0x160
        self.obj_list_addr = 0x40000
        self.mock_mem.write_u64(self.obj_iface_addr + 0x158, self.obj_list_addr)
        self.mock_mem.write_i32(self.obj_iface_addr + 0x160, 3)

        # Entity 1: Mushroom 1 (distance 0m)
        self.ent1_addr = 0x50000
        self.ent1_mi = 0x51000
        self.mock_mem.write_u64(self.obj_list_addr + 0, self.ent1_addr)
        self.mock_mem.write_vec3(self.ent1_addr + 0x90, 100.0, 200.0, 10.0)
        self.mock_mem.write_u64(self.ent1_addr + 0x20, self.ent1_mi)
        self.mock_mem.write_u32(self.ent1_mi + 0x18, 0x3E4EB3E5)

        # Entity 2: Mushroom 2 (distance 5m)
        self.ent2_addr = 0x60000
        self.ent2_mi = 0x61000
        self.mock_mem.write_u64(self.obj_list_addr + 8, self.ent2_addr)
        self.mock_mem.write_vec3(self.ent2_addr + 0x90, 103.0, 204.0, 10.0)  # dx=3, dy=4 -> dist=5.0
        self.mock_mem.write_u64(self.ent2_addr + 0x20, self.ent2_mi)
        self.mock_mem.write_u32(self.ent2_mi + 0x18, 0xD674355F)

        # Entity 3: Rock (distance 50m)
        self.ent3_addr = 0x70000
        self.ent3_mi = 0x71000
        self.mock_mem.write_u64(self.obj_list_addr + 16, self.ent3_addr)
        self.mock_mem.write_vec3(self.ent3_addr + 0x90, 150.0, 200.0, 10.0)  # dist=50.0
        self.mock_mem.write_u64(self.ent3_addr + 0x20, self.ent3_mi)
        self.mock_mem.write_u32(self.ent3_mi + 0x18, 0xF1B805FD)

        # PickupPool setup:
        # list_ptr at +0x100, max_items at +0x108
        self.pck_list_addr = 0x80000
        self.mock_mem.write_u64(self.pck_iface_addr + 0x100, self.pck_list_addr)
        self.mock_mem.write_i32(self.pck_iface_addr + 0x108, 1)

        # Pickup 1: Weapon Drop (distance 2.0m)
        self.pck1_addr = 0x90000
        self.pck1_mi = 0x91000
        self.mock_mem.write_u64(self.pck_list_addr + 0, self.pck1_addr)
        self.mock_mem.write_vec3(self.pck1_addr + 0x90, 102.0, 200.0, 10.0)
        self.mock_mem.write_u64(self.pck1_addr + 0x20, self.pck1_mi)
        self.mock_mem.write_u32(self.pck1_mi + 0x18, 0xDFE37640)

        # Memory state
        self.gta_mem.world_ptr = self.world_ptr_addr
        self.gta_mem.replay_interface_ptr = self.replay_ptr_addr

        self.gta = GTA5(memory_backend=self.mock_mem)
        self.gta._memory = self.gta_mem
        self.gta._player = Player(self.gta_mem)
        self.gta._world = World(self.gta_mem, self.gta._player)

    def test_get_objects_all(self):
        objs = self.gta.world.get_objects()
        self.assertEqual(len(objs), 3)

        # Sorted by distance
        self.assertEqual(objs[0].address, self.ent1_addr)
        self.assertAlmostEqual(objs[0].distance, 0.0)
        self.assertEqual(objs[0].model_hash, 0x3E4EB3E5)
        self.assertEqual(objs[0].model_hash_hex, "0x3E4EB3E5")
        self.assertEqual(objs[0].tag, "OBJ")

        self.assertEqual(objs[1].address, self.ent2_addr)
        self.assertAlmostEqual(objs[1].distance, 5.0)
        self.assertEqual(objs[1].model_hash, 0xD674355F)

        self.assertEqual(objs[2].address, self.ent3_addr)
        self.assertAlmostEqual(objs[2].distance, 50.0)

    def test_get_objects_with_radius(self):
        # Only objects within 10 meters (Entity 1 and 2)
        objs = self.gta.world.get_objects(radius=10.0)
        self.assertEqual(len(objs), 2)
        self.assertEqual(objs[0].address, self.ent1_addr)
        self.assertEqual(objs[1].address, self.ent2_addr)

    def test_get_objects_with_hash_filter(self):
        # Filter by single int hash
        shrooms = self.gta.world.get_objects(hashes=0x3E4EB3E5)
        self.assertEqual(len(shrooms), 1)
        self.assertEqual(shrooms[0].address, self.ent1_addr)

        # Filter by hex string
        shrooms_hex = self.gta.world.get_objects(hashes="0xd674355f")
        self.assertEqual(len(shrooms_hex), 1)
        self.assertEqual(shrooms_hex[0].address, self.ent2_addr)

        # Filter by list of hashes
        both = self.gta.world.get_objects(hashes=[0x3E4EB3E5, "0xD674355F"])
        self.assertEqual(len(both), 2)

    def test_get_pickups(self):
        pickups = self.gta.world.get_pickups()
        self.assertEqual(len(pickups), 1)
        pck = pickups[0]
        self.assertEqual(pck.address, self.pck1_addr)
        self.assertEqual(pck.tag, "PCK")
        self.assertAlmostEqual(pck.distance, 2.0)
        self.assertEqual(pck.model_hash, 0xDFE37640)

    def test_get_all_combined(self):
        all_entities = self.gta.world.get_all()
        self.assertEqual(len(all_entities), 4)

        # Sorted by distance:
        # ent1 (0.0m) -> pck1 (2.0m) -> ent2 (5.0m) -> ent3 (50.0m)
        self.assertEqual(all_entities[0].address, self.ent1_addr)
        self.assertEqual(all_entities[1].address, self.pck1_addr)
        self.assertEqual(all_entities[2].address, self.ent2_addr)
        self.assertEqual(all_entities[3].address, self.ent3_addr)

    def test_find_nearest(self):
        # Nearest mushroom of type 2
        nearest = self.gta.world.find_nearest(hashes=0xD674355F)
        self.assertIsNotNone(nearest)
        self.assertEqual(nearest.address, self.ent2_addr)

        # None if not found within max_distance
        none_found = self.gta.world.find_nearest(hashes=0xD674355F, max_distance=3.0)
        self.assertIsNone(none_found)

    def test_pool_16byte_stride_support(self):
        # Test where entity pointers are separated by 16 bytes (pointer + handle/flags)
        stride_list_addr = 0x95000
        self.mock_mem.write_u64(self.obj_iface_addr + 0x158, stride_list_addr)
        self.mock_mem.write_i32(self.obj_iface_addr + 0x160, 2)

        # Entity 1 at offset 0
        self.mock_mem.write_u64(stride_list_addr + 0, self.ent1_addr)
        # Handle/flags at offset 8 (not a pointer)
        self.mock_mem.write_u64(stride_list_addr + 8, 1)

        # Entity 2 at offset 16
        self.mock_mem.write_u64(stride_list_addr + 16, self.ent2_addr)
        # Handle/flags at offset 24
        self.mock_mem.write_u64(stride_list_addr + 24, 2)

        objs = self.gta.world.get_objects()
        self.assertEqual(len(objs), 2)
        self.assertEqual(objs[0].address, self.ent1_addr)
        self.assertEqual(objs[1].address, self.ent2_addr)

    def test_replay_interface_signature_scan(self):
        mem = MockWorldMemory()
        gta_mem = GtaMemory(memory_backend=mem)
        gta_mem.base_addr = 0x10000
        gta_mem.mod_size = 0x1000

        # Pattern: \x48\x8D\x0D (disp) \x48\x8B\xD7\xE8
        code = (
            b"\x90\x90"  # offset 2
            b"\x48\x8D\x0D" + struct.pack("<i", 0x2345) +
            b"\x48\x8B\xD7\xE8"
        )
        mem.write_bytes(0x10000, code)

        found = gta_mem.scan_replay_interface()
        # rip = base (0x10000) + pos (2) + instr_len (7) = 0x10009
        # replay_ptr = 0x10009 + 0x2345 = 0x1234E
        self.assertEqual(found, 0x10009 + 0x2345)

    def test_normalize_hashes(self):
        self.assertIsNone(_normalize_hashes(None))
        self.assertEqual(_normalize_hashes(0x12345678), {0x12345678})
        self.assertEqual(_normalize_hashes("0x12345678"), {0x12345678})
        self.assertEqual(_normalize_hashes(["0x1234", 0x5678]), {0x1234, 0x5678})


if __name__ == "__main__":
    unittest.main()
