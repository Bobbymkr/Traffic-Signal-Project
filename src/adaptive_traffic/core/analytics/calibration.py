"""Per-junction ROI polygon and 4-point homography calibration.

Allows adapting QueueEstimator to arbitrary camera pole heights and viewing
angles without retraining the detector: four pixel points on an approach
road patch map to ground-plane meters (x_m across lanes, y_m upstream from
the stop line).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

Point2D = Tuple[float, float]


def point_in_polygon(pt: Point2D, polygon: Sequence[Point2D]) -> bool:
    """Ray-casting point-in-polygon check (inclusive of simple interiors)."""
    if len(polygon) < 3:
        return False
    x, y = pt
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def compute_homography(
    src_px: Sequence[Point2D],
    dst_m: Sequence[Point2D],
) -> List[List[float]]:
    """Compute a 3x3 pixel-to-ground homography from 4 corresponding points."""
    if len(src_px) != 4 or len(dst_m) != 4:
        raise ValueError("Homography requires exactly 4 source and 4 destination points")
    src = np.asarray(src_px, dtype=np.float32)
    dst = np.asarray(dst_m, dtype=np.float32)
    mat = cv2.getPerspectiveTransform(src, dst)
    return [[float(v) for v in row] for row in mat.tolist()]


def project_point_meters(
    homography: Sequence[Sequence[float]],
    pt: Point2D,
) -> Point2D:
    """Project an image pixel (x, y) onto ground-plane meters (x_m, y_m)."""
    h = np.asarray(homography, dtype=np.float64)
    vec = np.array([pt[0], pt[1], 1.0], dtype=np.float64)
    mapped = h @ vec
    w = mapped[2] if abs(mapped[2]) > 1e-9 else 1e-9
    return float(mapped[0] / w), float(mapped[1] / w)


def bbox_ground_point(bbox: Tuple[int, int, int, int]) -> Point2D:
    """Bottom-center of a bounding box (road-contact proxy)."""
    x1, _y1, x2, y2 = bbox
    return ((x1 + x2) / 2.0, float(y2))


@dataclass
class ApproachCalibration:
    """ROI polygon and optional homography for one calibrated approach/lane."""

    direction: str
    lane_idx: int = 0
    roi_polygon: List[Point2D] = field(default_factory=list)
    homography: Optional[List[List[float]]] = None

    def contains(self, pt: Point2D) -> bool:
        return point_in_polygon(pt, self.roi_polygon)

    def distance_to_stop_line_m(self, pt: Point2D) -> Optional[float]:
        if self.homography is None:
            return None
        _xm, ym = project_point_meters(self.homography, pt)
        return max(0.0, float(ym))


@dataclass
class JunctionCalibration:
    """Full camera calibration bundle for one intersection."""

    camera_id: str
    image_width_px: int = 640
    image_height_px: int = 480
    approaches: List[ApproachCalibration] = field(default_factory=list)

    def match_bbox(self, bbox: Tuple[int, int, int, int]) -> Optional[ApproachCalibration]:
        pt = bbox_ground_point(bbox)
        for app in self.approaches:
            if app.contains(pt):
                return app
        return None

    def to_json(self, path: str | Path) -> None:
        data = {
            "camera_id": self.camera_id,
            "image_width_px": self.image_width_px,
            "image_height_px": self.image_height_px,
            "approaches": [
                {
                    "direction": a.direction,
                    "lane_idx": a.lane_idx,
                    "roi_polygon": [list(p) for p in a.roi_polygon],
                    "homography": a.homography,
                }
                for a in self.approaches
            ],
        }
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")

    @classmethod
    def from_json(cls, path: str | Path) -> "JunctionCalibration":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        approaches = [
            ApproachCalibration(
                direction=a["direction"],
                lane_idx=int(a.get("lane_idx", 0)),
                roi_polygon=[(float(x), float(y)) for x, y in a.get("roi_polygon", [])],
                homography=a.get("homography"),
            )
            for a in raw.get("approaches", [])
        ]
        return cls(
            camera_id=raw["camera_id"],
            image_width_px=int(raw.get("image_width_px", 640)),
            image_height_px=int(raw.get("image_height_px", 480)),
            approaches=approaches,
        )
