from abc import ABC, abstractmethod
from typing import Optional, Tuple
import struct


class BaseMemory(ABC):
    """Abstract interface for process memory operations."""

    @abstractmethod
    def read_bytes(self, addr: int, size: int) -> Optional[bytes]:
        """Reads raw bytes from process memory."""
        pass

    def read_u64(self, addr: int) -> int:
        data = self.read_bytes(addr, 8)
        return struct.unpack("<Q", data)[0] if data and len(data) == 8 else 0

    def read_u32(self, addr: int) -> int:
        data = self.read_bytes(addr, 4)
        return struct.unpack("<I", data)[0] if data and len(data) == 4 else 0

    def read_i32(self, addr: int) -> int:
        data = self.read_bytes(addr, 4)
        return struct.unpack("<i", data)[0] if data and len(data) == 4 else 0

    def read_float(self, addr: int) -> float:
        data = self.read_bytes(addr, 4)
        return struct.unpack("<f", data)[0] if data and len(data) == 4 else 0.0

    def read_vec3(self, addr: int) -> Tuple[float, float, float]:
        data = self.read_bytes(addr, 12)
        return struct.unpack("<fff", data) if data and len(data) == 12 else (0.0, 0.0, 0.0)


class BaseGame(ABC):
    """Abstract base class for all supported games in obb."""

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Checks if the game process is running and accessible."""
        pass

    @abstractmethod
    def connect(self) -> bool:
        """Attaches to the game process."""
        pass

    @abstractmethod
    def disconnect(self) -> None:
        """Detaches from the game process."""
        pass
