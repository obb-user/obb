import ctypes
from ctypes import wintypes as wt
import math
import os
import re
import struct
import sys
from typing import List, Optional, Pattern, Tuple

from obb.games.base import BaseMemory
from obb.utils import log

# Win32 Constants
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010

if sys.platform == "win32":
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
else:
    kernel32 = None


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("th32ModuleID", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD),
        ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.c_void_p),
        ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE),
        ("szModule", wt.WCHAR * 256),
        ("szExePath", wt.WCHAR * 260),
    ]


# Signatures for WorldPtr (CPedFactory) across GTA V / FiveM / Region MP builds
WORLD_PATTERNS = [
    (re.compile(b"\x48\x8B\x05(....)\x33\xD2\x48\x8B\x40\x08\x8A\xCA\x48\x85\xC0\x74\x16\x48\x8B", re.DOTALL), 3, 7),
    (re.compile(b"\x48\x8B\x05(....)\x45.{1,4}\x48\x8B\x48\x08", re.DOTALL), 3, 7),
    (re.compile(b"\x48\x8B\x05(....)\x48\x8B\x48\x08\x48\x85\xC9", re.DOTALL), 3, 7),
    (re.compile(b"\x48\x8B\x05(....)\x45\x33\xC9\x48\x8B\x88", re.DOTALL), 3, 7),
]

# Signatures for ReplayInterface (World Entity Pools)
REPLAY_PATTERNS = [
    (re.compile(b"\x48\x8D\x0D(....)\x48\x8B\xD7\xE8", re.DOTALL), 3, 7),
    (re.compile(b"\x48\x8D\x0D(....)\x8A\xD8\xE8", re.DOTALL), 3, 7),
]

# Fast direct offset & dynamic signature for ViewProjectionMatrix (Camera)
VIEW_MATRIX_DIRECT_OFFSET = 0x23E9790
VIEWPORT_PATTERNS = [
    # mov rdx, [rip+disp32] (CViewport pointer) + lea rbp, [rip+disp32] + mov rcx, rbp
    (re.compile(b"\x48\x8B\x15(....)\x48\x8D\x2D(....)\x48\x8B\xCD", re.DOTALL), 3, 7),
]
VIEW_MATRIX_PATTERNS = [
    # lea rax, [rbp+XX] (4 bytes) + lea rcx, [rip+disp32] (7 bytes) + mov ...
    (re.compile(b"\x48\x8D\x45.\x48\x8D\x0D(....)\x45\x8A", re.DOTALL), 7, 11),
]

TARGET_PROCESSES = [
    "regmp_gameprocess.exe",
    "gta5.exe",
    "fivem_gtaprocess.exe",
    "fivem_b",
    "ragemp_v.exe",
]


class WinMemoryReader(BaseMemory):
    """Direct Windows Virtual Memory reader via kernel32.ReadProcessMemory."""

    def __init__(self, handle: Optional[int] = None):
        self.handle = handle

    def read_bytes(self, addr: int, size: int) -> Optional[bytes]:
        if not self.handle or not addr or addr < 0x10000 or addr > 0x7FFFFFFFFFFF:
            return None
        buf = ctypes.create_string_buffer(size)
        read = ctypes.c_size_t(0)
        if kernel32.ReadProcessMemory(self.handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(read)):
            return buf.raw[:read.value]
        return None


class GtaMemory:
    """
    Manages process detection, memory reading, and signature scanning
    for GTA V / FiveM / Region MP.
    """

    def __init__(self, memory_backend: Optional[BaseMemory] = None):
        self.pid: Optional[int] = None
        self.process_name: Optional[str] = None
        self.handle: Optional[int] = None
        self.base_addr: Optional[int] = None
        self.mod_size: Optional[int] = None
        self.world_ptr: Optional[int] = None
        self.replay_interface_ptr: Optional[int] = None
        self.view_matrix_ptr: Optional[int] = None
        self.mem: BaseMemory = memory_backend if memory_backend else WinMemoryReader()

    @property
    def is_connected(self) -> bool:
        """Returns True if connected to game memory and WorldPtr is resolved."""
        return bool(self.world_ptr and (self.handle or not isinstance(self.mem, WinMemoryReader)))

    def find_process(self, targets: Optional[List[str]] = None) -> Tuple[Optional[int], Optional[str]]:
        """Finds target game process PID and name."""
        if not kernel32:
            return None, None
        targets_set = {t.lower() for t in (targets or TARGET_PROCESSES)}
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == -1 or not snap:
            return None, None

        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)

        found_pid, found_name = None, None
        if kernel32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                proc_name = pe.szExeFile.lower()
                if any(t in proc_name for t in targets_set):
                    found_pid = pe.th32ProcessID
                    found_name = pe.szExeFile
                    break
                if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                    break

        kernel32.CloseHandle(snap)
        return found_pid, found_name

    def get_module_info(self, pid: int) -> Tuple[Optional[int], Optional[int]]:
        """Retrieves main module base address and size."""
        if not kernel32:
            return None, None
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
        if snap == -1 or not snap:
            return None, None

        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(MODULEENTRY32W)
        base_addr, mod_size = None, None

        if kernel32.Module32FirstW(snap, ctypes.byref(me)):
            base_addr = me.modBaseAddr
            mod_size = me.modBaseSize

        kernel32.CloseHandle(snap)
        return base_addr, mod_size

    def _read_module_dump(self) -> Optional[bytes]:
        if not self.base_addr or not self.mod_size:
            return None
        # Scan up to 128MB of module code in 1MB chunks to tolerate guard/unmapped pages
        total_size = min(self.mod_size, 0x08000000)
        chunk = 0x100000
        buf = bytearray(total_size)
        any_read = False
        for off in range(0, total_size, chunk):
            sz = min(chunk, total_size - off)
            part = self.mem.read_bytes(self.base_addr + off, sz)
            if part:
                buf[off:off + len(part)] = part
                any_read = True
        return bytes(buf) if any_read else None

    def _scan_rip_patterns(self, data: bytes, patterns: List[Tuple[Pattern[bytes], int, int]]) -> Optional[int]:
        if not self.base_addr or not data:
            return None
        for pattern, disp_offset, instr_len in patterns:
            match = pattern.search(data)
            if match:
                pos = match.start()
                rip = self.base_addr + pos + instr_len
                disp = struct.unpack("<i", data[pos + disp_offset: pos + disp_offset + 4])[0]
                return rip + disp
        return None

    def scan_world_ptr(self, module_dump: Optional[bytes] = None) -> Optional[int]:
        """Scans module memory to dynamically resolve WorldPtr."""
        data = module_dump if module_dump is not None else self._read_module_dump()
        if not data:
            return None
        addr = self._scan_rip_patterns(data, WORLD_PATTERNS)
        if addr:
            log.debug(f"[GTA5] Found WorldPtr: {hex(addr)}")
        return addr

    def scan_replay_interface(self, module_dump: Optional[bytes] = None) -> Optional[int]:
        """Scans module memory to dynamically resolve ReplayInterface pointer."""
        data = module_dump if module_dump is not None else self._read_module_dump()
        if not data:
            return None
        addr = self._scan_rip_patterns(data, REPLAY_PATTERNS)
        if addr:
            log.debug(f"[GTA5] Found ReplayInterface: {hex(addr)}")
        return addr

    def _validate_view_matrix(self, addr: int) -> bool:
        """Validates that a ViewMatrix address produces valid projection depth for LocalPlayer."""
        buf = self.mem.read_bytes(addr, 64)
        if not buf or len(buf) != 64:
            return False
        floats = struct.unpack("<16f", buf)
        if not all(math.isfinite(v) for v in floats):
            return False

        fx, fy, fz = floats[3], floats[7], floats[11]
        if (fx * fx + fy * fy + fz * fz) < 1e-6:
            return False

        ped = self.get_local_ped()
        if not ped:
            return False
        px, py, pz = self.mem.read_vec3(ped + 0x90)
        if px == 0.0 and py == 0.0 and pz == 0.0:
            return False

        w = px * fx + py * fy + pz * fz + floats[15]
        return 0.1 < w < 200.0

    def scan_view_matrix(self, module_dump: Optional[bytes] = None) -> Optional[int]:
        """Resolves ViewProjectionMatrix address via CViewport signature, direct offset, or fallback signature."""
        if not self.base_addr:
            return None

        # 1. Prefer live CViewport ViewMatrix via signature scan
        data = module_dump if module_dump is not None else self._read_module_dump()
        if data:
            vp_ptr = self._scan_rip_patterns(data, VIEWPORT_PATTERNS)
            if vp_ptr:
                vp = self.mem.read_u64(vp_ptr)
                if vp and vp > 0x10000:
                    for off in (0x250, 0x24C):
                        vp_matrix = vp + off
                        if self._validate_view_matrix(vp_matrix):
                            log.debug(f"[GTA5] Found ViewMatrix (CViewport+0x{off:X}): {hex(vp_matrix)}")
                            return vp_matrix

        # 2. Fast direct offset check validated against LocalPlayer
        candidate = self.base_addr + VIEW_MATRIX_DIRECT_OFFSET
        if self._validate_view_matrix(candidate):
            log.debug(f"[GTA5] Found ViewMatrix (direct): {hex(candidate)}")
            return candidate

        # 3. Fallback ViewMatrix signature scan
        if data:
            addr = self._scan_rip_patterns(data, VIEW_MATRIX_PATTERNS)
            if addr:
                log.debug(f"[GTA5] Found ViewMatrix (signature): {hex(addr)}")
                return addr

        return None

    def connect(self) -> bool:
        """Attaches to the running game process and scans memory signatures."""
        if self.is_connected:
            return True

        if not kernel32:
            log.error("[GTA5] Windows kernel32 is required to attach to game process.")
            return False

        self.pid, self.process_name = self.find_process()
        if not self.pid:
            return False

        self.handle = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, self.pid)
        if not self.handle:
            log.warning("[GTA5] Failed to OpenProcess. Run as Administrator.")
            return False

        if isinstance(self.mem, WinMemoryReader):
            self.mem.handle = self.handle

        self.base_addr, self.mod_size = self.get_module_info(self.pid)
        if not self.base_addr:
            self.disconnect()
            return False

        module_dump = self._read_module_dump()
        self.world_ptr = self.scan_world_ptr(module_dump)
        if not self.world_ptr:
            log.warning("[GTA5] WorldPtr signature not found.")
            self.disconnect()
            return False

        self.replay_interface_ptr = self.scan_replay_interface(module_dump)
        if not self.replay_interface_ptr:
            log.warning("[GTA5] ReplayInterface signature not found. World objects may be unavailable.")

        self.view_matrix_ptr = self.scan_view_matrix(module_dump)
        if not self.view_matrix_ptr:
            log.warning("[GTA5] ViewMatrix signature not found. Camera telemetry may be unavailable.")

        return True

    def get_local_ped(self) -> int:
        """Resolves pointer to LocalPlayer (CPed). Returns 0 if not in game/world."""
        if not self.world_ptr:
            return 0
        world_val = self.mem.read_u64(self.world_ptr)
        if not world_val:
            return 0
        return self.mem.read_u64(world_val + 0x08)

    def read_view_matrix(self) -> Optional[Tuple[float, ...]]:
        """Reads 16 floats (4x4 ViewProjectionMatrix) from memory."""
        if not self.view_matrix_ptr:
            return None
        buf = self.mem.read_bytes(self.view_matrix_ptr, 64)
        if not buf or len(buf) != 64:
            return None
        return struct.unpack("<16f", buf)

    def get_replay_interface(self) -> int:
        """Resolves pointer to ReplayInterface. Returns 0 if not available."""
        if not self.replay_interface_ptr:
            return 0
        return self.mem.read_u64(self.replay_interface_ptr)

    def get_object_interface(self) -> int:
        """Resolves pointer to ObjectInterface (ObjectPool)."""
        replay = self.get_replay_interface()
        if not replay:
            return 0
        return self.mem.read_u64(replay + 0x28)

    def get_pickup_interface(self) -> int:
        """Resolves pointer to PickupInterface (PickupPool)."""
        replay = self.get_replay_interface()
        if not replay:
            return 0
        return self.mem.read_u64(replay + 0x20)

    def disconnect(self) -> None:
        """Closes handle and clears state."""
        if self.handle and kernel32:
            kernel32.CloseHandle(self.handle)
            self.handle = None
        if isinstance(self.mem, WinMemoryReader):
            self.mem.handle = None
        self.pid = None
        self.process_name = None
        self.base_addr = None
        self.mod_size = None
        self.world_ptr = None
        self.replay_interface_ptr = None
        self.view_matrix_ptr = None
