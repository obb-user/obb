import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, overload

import cv2
import mss
import numpy as np

from .geometry import Color, Point, Region

# Thread-local storage for mss instances
_THREAD_LOCAL = threading.local()

# In-memory template image cache to avoid disk reads on every loop frame
_IMAGE_CACHE_LOCK = threading.RLock()
_IMAGE_CACHE: dict[str, np.ndarray] = {}


@dataclass(slots=True)
class Match(Region):
    """Результат поиска на экране (шаблон или цвет): область Region с центром (.center) и метрикой."""
    score: float | None = None
    pixel_count: int | None = None
    name: str | None = None

    def __repr__(self) -> str:
        parts = [f"x={self.x}", f"y={self.y}", f"w={self.width}", f"h={self.height}"]
        if self.name is not None:
            parts.append(f"name={self.name!r}")
        if self.score is not None:
            parts.append(f"score={self.score:.3f}")
        if self.pixel_count is not None:
            parts.append(f"pixel_count={self.pixel_count}")
        return f"Match({', '.join(parts)})"


def _get_mss() -> mss.mss:
    if not hasattr(_THREAD_LOCAL, "sct"):
        _THREAD_LOCAL.sct = mss.mss()
    return _THREAD_LOCAL.sct


def _get_primary_monitor(sct: mss.mss | None = None) -> dict:
    """Returns the primary monitor dict from mss (checking is_primary, then (0, 0))."""
    sct = sct or _get_mss()
    displays = sct.monitors[1:]
    for mon in displays:
        if mon.get("is_primary"):
            return mon
    for mon in displays:
        if mon.get("left") == 0 and mon.get("top") == 0:
            return mon
    return displays[0] if displays else sct.monitors[0]


def _resolve_region_offset(region: Region | tuple[int, int, int, int] | None) -> tuple[int, int]:
    """Returns (offset_x, offset_y) in virtual screen coordinates for region or primary monitor."""
    if region is not None:
        if isinstance(region, Region):
            return int(region.x), int(region.y)
        return int(region[0]), int(region[1])
    mon = _get_primary_monitor()
    return int(mon.get("left", 0)), int(mon.get("top", 0))


def _load_template(template: str | Path | np.ndarray, grayscale: bool = False) -> np.ndarray:
    """Loads and caches template image from path or validates numpy array."""
    if isinstance(template, np.ndarray):
        if grayscale and len(template.shape) == 3:
            return cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
        return template

    path_str = str(template).strip()
    while (path_str.startswith('"') and path_str.endswith('"')) or (path_str.startswith("'") and path_str.endswith("'")):
        path_str = path_str[1:-1].strip()
    cache_key = f"{path_str}:gray={grayscale}"
    with _IMAGE_CACHE_LOCK:
        cached = _IMAGE_CACHE.get(cache_key)
        if cached is not None:
            return cached

    read_flag = cv2.IMREAD_GRAYSCALE if grayscale else cv2.IMREAD_COLOR

    from . import _vfs
    if _vfs.is_active():
        raw_bytes = _vfs.get_asset_bytes(path_str)
        if raw_bytes is not None:
            arr = np.frombuffer(raw_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, read_flag)
            if img is None:
                raise ValueError(f"Failed to decode virtual image asset: {path_str}")
            with _IMAGE_CACHE_LOCK:
                _IMAGE_CACHE[cache_key] = img
            return img

    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"Template image not found: {path_str}")

    raw_bytes = p.read_bytes()
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, read_flag)
    if img is None:
        raise ValueError(f"Failed to decode image file: {path_str}")

    with _IMAGE_CACHE_LOCK:
        _IMAGE_CACHE[cache_key] = img
    return img


class Screen:
    """High-performance computer vision & screen capture utilities."""

    @staticmethod
    def size() -> tuple[int, int]:
        """Returns the primary monitor resolution (width, height)."""
        mon = _get_primary_monitor()
        return (int(mon["width"]), int(mon["height"]))

    @overload
    @staticmethod
    def shot(
        region: Region | tuple[int, int, int, int] | None = None,
        save: None = None,
        format: None = None,
        quality: int = 95,
    ) -> np.ndarray: ...

    @overload
    @staticmethod
    def shot(
        region: Region | tuple[int, int, int, int] | None = None,
        save: str | Path = ...,
        format: None = None,
        quality: int = 95,
    ) -> Path: ...

    @overload
    @staticmethod
    def shot(
        region: Region | tuple[int, int, int, int] | None = None,
        save: str | Path | None = None,
        format: Literal["png", "jpg", "jpeg", "webp", "bmp"] = ...,
        quality: int = 95,
    ) -> bytes: ...

    @staticmethod
    def shot(
        region: Region | tuple[int, int, int, int] | None = None,
        save: str | Path | None = None,
        format: str | None = None,
        quality: int = 95,
    ) -> np.ndarray | bytes | Path:
        """Captures screen as BGR numpy array, encoded bytes, or saves directly to a file.

        Args:
            region: Optional (x, y, width, height) or Region object.
            save: Optional file path to save the screenshot (creates folders, supports Unicode paths).
            format: Optional image encoding format ('png', 'jpg', 'jpeg', 'webp', 'bmp') to return bytes.
            quality: Compression quality (1-100) for JPEG/WEBP encoding.
        """
        sct = _get_mss()
        if region is not None:
            if isinstance(region, Region):
                rx, ry, rw, rh = region.x, region.y, region.width, region.height
            else:
                rx, ry, rw, rh = region
            monitor = {"left": int(rx), "top": int(ry), "width": int(rw), "height": int(rh)}
        else:
            monitor = _get_primary_monitor(sct)

        raw = sct.grab(monitor)
        # Convert BGRA to BGR
        frame = np.array(raw, dtype=np.uint8)
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

        if save is None and format is None:
            return frame

        ext = (format or (Path(save).suffix.lstrip(".") if save else "") or "png").strip().lower()
        if ext == "jpeg":
            ext = "jpg"

        q = max(1, min(100, int(quality)))
        encode_params: list[int] = []
        if ext == "jpg":
            encode_params = [cv2.IMWRITE_JPEG_QUALITY, q]
        elif ext == "webp":
            encode_params = [cv2.IMWRITE_WEBP_QUALITY, q]

        ok, buf = cv2.imencode(f".{ext}", frame, encode_params)
        if not ok:
            raise ValueError(f"Failed to encode screenshot as .{ext}")
        raw_bytes = buf.tobytes()

        if save is not None:
            target = Path(save)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw_bytes)
            if format is None:
                return target

        return raw_bytes

    @staticmethod
    def pixel(x: int, y: int) -> Color:
        """Returns the RGB Color of the pixel at (x, y)."""
        sct = _get_mss()
        monitor = {"left": int(x), "top": int(y), "width": 1, "height": 1}
        raw = sct.grab(monitor)
        # raw pixel is BGRA
        b, g, r = raw.pixel(0, 0)[:3]
        return Color(r=int(r), g=int(g), b=int(b))

    @classmethod
    def find(
        cls,
        template: str | Path | np.ndarray,
        region: Region | tuple[int, int, int, int] | None = None,
        threshold: float = 0.85,
        grayscale: bool = False,
    ) -> Match | None:
        """Finds the best template match on screen with bbox, center, and confidence score.

        Args:
            template: File path or numpy array of image to find.
            region: Optional search area (x, y, width, height).
            threshold: Minimum correlation score (0.0 to 1.0, default 0.85).
            grayscale: Set True for faster matching if color does not matter.

        Returns:
            Match(x, y, width, height, score) if match score >= threshold, else None.
            Use `.bbox` for Region, `.center` for Point(cx, cy), and `.score` for confidence.
        """
        tmpl = _load_template(template, grayscale=grayscale)
        screen_img = cls.shot(region=region)
        if grayscale:
            screen_img = cv2.cvtColor(screen_img, cv2.COLOR_BGR2GRAY)

        th, tw = tmpl.shape[:2]
        sh, sw = screen_img.shape[:2]

        if sh < th or sw < tw:
            return None

        res = cv2.matchTemplate(screen_img, tmpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)

        if max_val >= threshold:
            offset_x, offset_y = _resolve_region_offset(region)
            return Match(
                x=int(offset_x + max_loc[0]),
                y=int(offset_y + max_loc[1]),
                width=int(tw),
                height=int(th),
                score=float(max_val),
            )

        return None

    @classmethod
    def find_all(
        cls,
        template: str | Path | np.ndarray,
        region: Region | tuple[int, int, int, int] | None = None,
        threshold: float = 0.85,
        max_results: int = 50,
        min_distance: int = 15,
        grayscale: bool = False,
    ) -> list[Match]:
        """Finds all occurrences of template on screen with distance filtering.

        Returns:
            List of Match objects ordered by descending match score.
        """
        tmpl = _load_template(template, grayscale=grayscale)
        screen_img = cls.shot(region=region)
        if grayscale:
            screen_img = cv2.cvtColor(screen_img, cv2.COLOR_BGR2GRAY)

        th, tw = tmpl.shape[:2]
        sh, sw = screen_img.shape[:2]

        if sh < th or sw < tw:
            return []

        res = cv2.matchTemplate(screen_img, tmpl, cv2.TM_CCOEFF_NORMED)
        y_locs, x_locs = np.where(res >= threshold)
        if len(x_locs) == 0:
            return []

        scores = res[y_locs, x_locs]
        order = np.argsort(scores)[::-1]

        offset_x, offset_y = _resolve_region_offset(region)

        matches: list[Match] = []
        for idx in order:
            x = int(x_locs[idx])
            y = int(y_locs[idx])
            score = float(scores[idx])
            m = Match(
                x=int(offset_x + x),
                y=int(offset_y + y),
                width=int(tw),
                height=int(th),
                score=score,
            )

            # Skip overlapping matches too close to each other
            center = m.center
            if any(center.distance_to(existing.center) < min_distance for existing in matches):
                continue

            matches.append(m)
            if len(matches) >= max_results:
                break

        return matches

    @classmethod
    def find_best(
        cls,
        templates: (
            Mapping[str, str | Path | np.ndarray]
            | Iterable[tuple[str, str | Path | np.ndarray] | str | Path | np.ndarray]
        ),
        region: Region | tuple[int, int, int, int] | None = None,
        threshold: float = 0.85,
        grayscale: bool = False,
    ) -> Match | None:
        """Finds the best matching template among a collection using a single screenshot.

        Args:
            templates: Dict {name: template}, list of (name, template) pairs, or list of templates.
            region: Optional search area (x, y, width, height).
            threshold: Minimum correlation score (0.0 to 1.0, default 0.85).
            grayscale: Set True for faster matching in grayscale.

        Returns:
            Match with `.name`, `.score`, `.bbox`, `.center`, or None if nothing matched.
        """
        entries: list[tuple[str, str | Path | np.ndarray]] = []
        if isinstance(templates, Mapping):
            for label, tpl in templates.items():
                entries.append((str(label), tpl))
        else:
            for idx, item in enumerate(templates):
                if isinstance(item, tuple) and len(item) == 2:
                    entries.append((str(item[0]), item[1]))
                elif isinstance(item, (str, Path)):
                    entries.append((Path(item).name, item))
                else:
                    entries.append((f"template_{idx}", item))

        if not entries:
            return None

        loaded: list[tuple[str, np.ndarray]] = [
            (label, _load_template(tpl, grayscale=grayscale))
            for label, tpl in entries
        ]

        screen_img = cls.shot(region=region)
        if grayscale:
            screen_img = cv2.cvtColor(screen_img, cv2.COLOR_BGR2GRAY)

        sh, sw = screen_img.shape[:2]
        offset_x, offset_y = _resolve_region_offset(region)

        best_match: Match | None = None
        best_score = -1.0

        for label, tmpl in loaded:
            th, tw = tmpl.shape[:2]
            if sh < th or sw < tw:
                continue

            res = cv2.matchTemplate(screen_img, tmpl, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            score = float(max_val)
            if score >= threshold and score > best_score:
                best_score = score
                best_match = Match(
                    x=int(offset_x + max_loc[0]),
                    y=int(offset_y + max_loc[1]),
                    width=int(tw),
                    height=int(th),
                    score=score,
                    name=label,
                )

        return best_match

    @classmethod
    def wait(
        cls,
        template: str | Path | np.ndarray,
        timeout: float = 10.0,
        step: float = 0.2,
        region: Region | tuple[int, int, int, int] | None = None,
        threshold: float = 0.85,
        grayscale: bool = False,
    ) -> Match | None:
        """Waits until template appears on screen or timeout expires.

        Returns:
            Match if found within timeout, else None.
        """
        start = time.time()
        while time.time() - start < timeout:
            match = cls.find(template, region=region, threshold=threshold, grayscale=grayscale)
            if match is not None:
                return match
            time.sleep(step)
        return None

    @classmethod
    def wait_vanish(
        cls,
        template: str | Path | np.ndarray,
        timeout: float = 10.0,
        step: float = 0.2,
        region: Region | tuple[int, int, int, int] | None = None,
        threshold: float = 0.85,
        grayscale: bool = False,
    ) -> bool:
        """Waits until template disappears from screen.
        
        Returns:
            True if template vanished within timeout, False if still present.
        """
        start = time.time()
        while time.time() - start < timeout:
            if cls.find(template, region=region, threshold=threshold, grayscale=grayscale) is None:
                return True
            time.sleep(step)
        return False

    @classmethod
    def _parse_color(cls, color: str | Color | tuple[int, int, int]) -> tuple[int, int, int]:
        """Returns (r, g, b) tuple."""
        if isinstance(color, str):
            c = Color.from_hex(color)
            return (c.r, c.g, c.b)
        elif isinstance(color, Color):
            return (color.r, color.g, color.b)
        elif isinstance(color, (tuple, list)) and len(color) >= 3:
            return (int(color[0]), int(color[1]), int(color[2]))
        raise ValueError(f"Invalid color specification: {color}")

    @classmethod
    def find_all_colors(
        cls,
        color: str | Color | tuple[int, int, int],
        tolerance: int = 15,
        min_pixels: int = 10,
        max_pixels: int = 0,
        min_width: int = 0,
        max_width: int = 0,
        min_height: int = 0,
        max_height: int = 0,
        region: Region | tuple[int, int, int, int] | None = None,
        frame: np.ndarray | None = None,
    ) -> list[Match]:
        """Находит все области (list[Match]) заданного цвета, отсортированные по убыванию площади."""
        r, g, b = cls._parse_color(color)
        target_bgr = np.array([b, g, r], dtype=np.int16)
        lower = np.clip(target_bgr - tolerance, 0, 255).astype(np.uint8)
        upper = np.clip(target_bgr + tolerance, 0, 255).astype(np.uint8)

        screen_img = frame if frame is not None else cls.shot(region=region)
        mask = cv2.inRange(screen_img, lower, upper)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return []

        contours = sorted(contours, key=cv2.contourArea, reverse=True)
        offset_x, offset_y = _resolve_region_offset(region)
        matches: list[Match] = []

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < min_pixels:
                continue
            if max_pixels > 0 and area > max_pixels:
                continue
            x, y, w, h = cv2.boundingRect(cnt)
            if min_width > 0 and w < min_width:
                continue
            if max_width > 0 and w > max_width:
                continue
            if min_height > 0 and h < min_height:
                continue
            if max_height > 0 and h > max_height:
                continue
            matches.append(
                Match(
                    int(offset_x + x),
                    int(offset_y + y),
                    int(w),
                    int(h),
                    pixel_count=int(area),
                )
            )

        return matches

    @classmethod
    def find_color(
        cls,
        color: str | Color | tuple[int, int, int],
        tolerance: int = 15,
        min_pixels: int = 10,
        max_pixels: int = 0,
        region: Region | tuple[int, int, int, int] | None = None,
        frame: np.ndarray | None = None,
    ) -> Match | None:
        """Находит область (Match / Region) наибольшего скопления пикселей заданного цвета.
        
        Args:
            color: Hex-строка (например: '#58920E'), объект Color или кортеж (r, g, b).
            tolerance: Допустимое отклонение по каждому каналу (0-255).
            min_pixels: Минимальное количество пикселей пятна.
            max_pixels: Максимальное количество пикселей (0 = без ограничений).
            region: Область поиска на экране (x, y, w, h).
            frame: Необязательный готовый BGR-кадр для избежания повторного захвата экрана.
            
        Returns:
            Match с координатами найденного пятна на экране (x, y, w, h) и pixel_count или None.
        """
        matches = cls.find_all_colors(
            color=color,
            tolerance=tolerance,
            min_pixels=min_pixels,
            max_pixels=max_pixels,
            region=region,
            frame=frame,
        )
        return matches[0] if matches else None

    @classmethod
    def count_color(
        cls,
        color: str | Color | tuple[int, int, int],
        tolerance: int = 0,
        region: Region | tuple[int, int, int, int] | None = None,
        frame: np.ndarray | None = None,
    ) -> int:
        """Считает количество пикселей заданного цвета в указанной области.
        
        Args:
            color: Hex-строка, Color или (r, g, b).
            tolerance: Допустимое отклонение (0-255).
            region: Область поиска на экране.
            frame: Необязательный готовый BGR-кадр.
            
        Returns:
            Количество найденных пикселей.
        """
        r, g, b = cls._parse_color(color)
        target_bgr = np.array([b, g, r], dtype=np.int16)
        lower = np.clip(target_bgr - tolerance, 0, 255).astype(np.uint8)
        upper = np.clip(target_bgr + tolerance, 0, 255).astype(np.uint8)

        screen_img = frame if frame is not None else cls.shot(region=region)
        mask = cv2.inRange(screen_img, lower, upper)
        return int(np.count_nonzero(mask))

