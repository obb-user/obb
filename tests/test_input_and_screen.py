import unittest
import numpy as np

from obb import Keyboard, Screen
from obb.games.base import BaseMemory
from obb.games.gta5.memory import GtaMemory, WORLD_PATTERNS
from obb.native_input import resolve_vk


class _ChunkedMockMemory(BaseMemory):
    def __init__(self, total_size: int, bad_offset: int):
        self.base_addr = 0x100000
        self.data = bytearray(total_size)
        self.bad_offset = bad_offset

    def read_bytes(self, addr: int, size: int):
        off = addr - self.base_addr
        if off < 0 or off + size > len(self.data):
            return None
        if off <= self.bad_offset < off + size:
            return None
        return bytes(self.data[off: off + size])


class TestObbExtensions(unittest.TestCase):
    def test_resolve_vk_special_keys(self):
        self.assertEqual(resolve_vk("f3"), 0x72)
        self.assertEqual(resolve_vk("f8"), 0x77)
        self.assertEqual(resolve_vk("f9"), 0x78)
        self.assertEqual(resolve_vk("tab"), 0x09)
        self.assertEqual(resolve_vk("pageup"), 0x21)
        self.assertEqual(resolve_vk("pgdn"), 0x22)
        self.assertEqual(resolve_vk("shift"), 0x10)
        self.assertIsInstance(Keyboard.is_pressed("f3"), bool)

    def test_screen_find_all_colors_and_count_color_with_frame(self):
        # 200x100 BGR image with two green (#13AA50 -> BGR 80,170,19) rectangles
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[20:50, 30:50] = (80, 170, 19)   # 20x30
        frame[10:30, 120:135] = (80, 170, 19) # 15x20

        matches = Screen.find_all_colors(
            "#13AA50",
            tolerance=5,
            min_pixels=100,
            min_width=10,
            max_width=30,
            region=(100, 200, 200, 100),
            frame=frame,
        )
        self.assertEqual(len(matches), 2)
        self.assertEqual((matches[0].x, matches[0].y, matches[0].width, matches[0].height), (130, 220, 20, 30))
        self.assertEqual((matches[1].x, matches[1].y, matches[1].width, matches[1].height), (220, 210, 15, 20))

        best = Screen.find_color("#13AA50", tolerance=5, min_pixels=100, region=(100, 200, 200, 100), frame=frame)
        self.assertIsNotNone(best)
        self.assertEqual((best.x, best.y), (130, 220))

        cnt = Screen.count_color("#13AA50", tolerance=5, frame=frame)
        self.assertEqual(cnt, 20 * 30 + 15 * 20)

    def test_chunked_module_dump_tolerates_unreadable_chunk(self):
        # 3MB module where middle 1MB chunk fails, signature sits in 3rd chunk
        mock = _ChunkedMockMemory(total_size=0x300000, bad_offset=0x100000)
        sig = b"\x48\x8B\x05\x10\x00\x00\x00\x48\x8B\x48\x08\x48\x85\xC9"
        sig_off = 0x200100
        mock.data[sig_off: sig_off + len(sig)] = sig

        gta_mem = GtaMemory(memory_backend=mock)
        gta_mem.base_addr = mock.base_addr
        gta_mem.mod_size = 0x300000

        dump = gta_mem._read_module_dump()
        self.assertIsNotNone(dump)
        ptr = gta_mem.scan_world_ptr(dump)
        self.assertEqual(ptr, mock.base_addr + sig_off + 7 + 0x10)
