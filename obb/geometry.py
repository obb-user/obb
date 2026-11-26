from dataclasses import dataclass
from typing import Union


@dataclass(slots=True)
class Point:
    """Represents an (x, y) coordinate on screen."""
    x: int
    y: int

    def to_tuple(self) -> tuple[int, int]:
        return (int(self.x), int(self.y))

    def offset(self, dx: int, dy: int) -> "Point":
        """Returns a new Point shifted by dx, dy."""
        return Point(int(self.x + dx), int(self.y + dy))

    def distance_to(self, other: Union["Point", tuple[int, int]]) -> float:
        """Euclidean distance to another point."""
        ox, oy = (other.x, other.y) if isinstance(other, Point) else other
        return float(((self.x - ox) ** 2 + (self.y - oy) ** 2) ** 0.5)

    def __iter__(self):
        yield int(self.x)
        yield int(self.y)

    def __repr__(self) -> str:
        return f"Point(x={int(self.x)}, y={int(self.y)})"


@dataclass(slots=True)
class Point3D:
    """Represents a 3D world coordinate (x, y, z)."""
    x: float
    y: float
    z: float

    def to_tuple(self) -> tuple[float, float, float]:
        return (float(self.x), float(self.y), float(self.z))

    def offset(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> "Point3D":
        """Returns a new Point3D shifted by dx, dy, dz."""
        return Point3D(float(self.x + dx), float(self.y + dy), float(self.z + dz))

    def distance_to(self, other: Union["Point3D", tuple[float, float, float]]) -> float:
        """3D Euclidean distance to another point."""
        ox, oy, oz = (other.x, other.y, other.z) if isinstance(other, Point3D) else other
        return float(((self.x - ox) ** 2 + (self.y - oy) ** 2 + (self.z - oz) ** 2) ** 0.5)

    def distance_2d_to(self, other: Union["Point3D", Point, tuple]) -> float:
        """Horizontal (2D XY) distance to another point."""
        if isinstance(other, (Point3D, Point)):
            ox, oy = other.x, other.y
        else:
            ox, oy = other[0], other[1]
        return float(((self.x - ox) ** 2 + (self.y - oy) ** 2) ** 0.5)

    def __iter__(self):
        yield float(self.x)
        yield float(self.y)
        yield float(self.z)

    def __repr__(self) -> str:
        return f"Point3D(x={self.x:.2f}, y={self.y:.2f}, z={self.z:.2f})"


@dataclass(slots=True)
class Region:
    """Represents a rectangular region on screen (x, y, width, height)."""
    x: int
    y: int
    width: int
    height: int

    @property
    def w(self) -> int:
        return self.width

    @property
    def h(self) -> int:
        return self.height

    @property
    def bbox(self) -> "Region":
        return self

    @property
    def left(self) -> int:
        return self.x

    @property
    def top(self) -> int:
        return self.y

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def center(self) -> Point:
        """Returns the center Point of this region."""
        return Point(
            int(self.x + self.width // 2),
            int(self.y + self.height // 2)
        )

    def contains(self, x: int, y: int) -> bool:
        """Checks if a point (x, y) is inside this region."""
        return self.x <= x < (self.x + self.width) and self.y <= y < (self.y + self.height)

    def to_tuple(self) -> tuple[int, int, int, int]:
        return (int(self.x), int(self.y), int(self.width), int(self.height))

    def to_bbox(self) -> tuple[int, int, int, int]:
        """Returns (left, top, right, bottom)."""
        return (int(self.x), int(self.y), int(self.right), int(self.bottom))

    def __iter__(self):
        yield int(self.x)
        yield int(self.y)
        yield int(self.width)
        yield int(self.height)

    def __repr__(self) -> str:
        return f"Region(x={self.x}, y={self.y}, w={self.width}, h={self.height})"


@dataclass(slots=True)
class Color:
    """Represents an RGB / RGBA color."""
    r: int
    g: int
    b: int
    a: int = 255

    def matches(self, other: "Color", tolerance: int = 0) -> bool:
        """Checks if two colors match within a tolerance (0-255)."""
        if tolerance == 0:
            return self.r == other.r and self.g == other.g and self.b == other.b
        return (
            abs(self.r - other.r) <= tolerance and
            abs(self.g - other.g) <= tolerance and
            abs(self.b - other.b) <= tolerance
        )

    def to_hex(self) -> str:
        return f"#{self.r:02X}{self.g:02X}{self.b:02X}"

    @classmethod
    def from_hex(cls, hex_str: str) -> "Color":
        """Creates a Color from a hex string (e.g. '#58920E' or '58920E')."""
        h = hex_str.lstrip("#")
        if len(h) == 6:
            return cls(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        elif len(h) == 8:
            return cls(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
        raise ValueError(f"Invalid hex color format: {hex_str}")

    def to_tuple(self) -> tuple[int, int, int]:
        return (self.r, self.g, self.b)

    def __repr__(self) -> str:
        return f"Color(r={self.r}, g={self.g}, b={self.b})"
