import math
from typing import Tuple

from obb.games.gta5.memory import GtaMemory
from obb.games.gta5.player import _calc_compass, _calc_heading


class Camera:
    """
    Provides real-time camera orientation (heading/yaw, pitch, compass, look vector)
    directly from the GTA V ViewProjectionMatrix in game memory.
    """

    def __init__(self, memory: GtaMemory):
        self.memory = memory
        self._retry_done = False

    def _ensure_address(self) -> int:
        if not self.memory.is_connected:
            self._retry_done = False
            return 0
        if not self.memory.view_matrix_ptr and not self._retry_done:
            if self.memory.get_local_ped():
                self._retry_done = True
                self.memory.view_matrix_ptr = self.memory.scan_view_matrix()
        return self.memory.view_matrix_ptr or 0

    @property
    def address(self) -> int:
        """Memory address of the active 4x4 ViewProjectionMatrix. 0 if unavailable."""
        return self._ensure_address()

    @property
    def exists(self) -> bool:
        """True if camera ViewMatrix is resolved and readable."""
        if not self._ensure_address():
            return False
        fx, fy, fz = self.forward
        return (fx * fx + fy * fy + fz * fz) > 1e-6

    @property
    def forward(self) -> Tuple[float, float, float]:
        """Normalized 3D look direction vector (fx, fy, fz) of the camera in world space."""
        if not self._ensure_address():
            return (0.0, 0.0, 0.0)
        matrix = self.memory.read_view_matrix()
        if not matrix:
            return (0.0, 0.0, 0.0)

        fx, fy, fz = matrix[3], matrix[7], matrix[11]
        if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(fz)):
            return (0.0, 0.0, 0.0)

        length = math.sqrt(fx * fx + fy * fy + fz * fz)
        if length < 1e-6:
            return (0.0, 0.0, 0.0)

        return (fx / length, fy / length, fz / length)

    @property
    def angles(self) -> Tuple[float, float]:
        """Returns (heading, pitch) in degrees from a single memory read."""
        fx, fy, fz = self.forward
        if fx == 0.0 and fy == 0.0 and fz == 0.0:
            return (0.0, 0.0)
        heading = _calc_heading(fx, fy)
        pitch = float(math.degrees(math.atan2(fz, math.hypot(fx, fy))))
        return (heading, pitch)

    @property
    def heading(self) -> float:
        """
        Horizontal camera direction in degrees [0.0, 360.0), matching GTA V heading
        (0=North, 90=West, 180=South, 270=East).
        """
        fx, fy, _ = self.forward
        return _calc_heading(fx, fy)

    @property
    def yaw(self) -> float:
        """Alias for camera.heading."""
        return self.heading

    @property
    def pitch(self) -> float:
        """Vertical camera tilt angle in degrees [-90.0, +90.0] (+ up, - down)."""
        _, pitch_deg = self.angles
        return pitch_deg

    @property
    def compass(self) -> str:
        """Compass direction of the camera ('N', 'NW', 'W', 'SW', 'S', 'SE', 'E', 'NE')."""
        return _calc_compass(self.heading)

    def __repr__(self) -> str:
        if not self.exists:
            return "Camera(offline)"
        heading, pitch = self.angles
        return f"Camera(heading={heading:.1f}° [{_calc_compass(heading)}], pitch={pitch:.1f}°)"
