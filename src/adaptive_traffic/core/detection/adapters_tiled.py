"""Composite detectors: tiled crops and two-model merge.

Both wrappers keep the DetectorPort contract and return one DetectionResult
in original-frame pixels. They add no new dependency — NMS uses the same
OpenCV call the ONNX adapter already uses.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from adaptive_traffic.core.detection.base import DetectorPort
from adaptive_traffic.core.domain import DetectionResult, VehicleDetection


def _merge(result: DetectionResult, detections: list[Any], iou_threshold: float) -> DetectionResult:
    """De-duplicate boxes with NMS, keeping the original detection objects."""
    if not detections:
        return DetectionResult(
            frame_id=result.frame_id,
            timestamp=result.timestamp,
            detections=[],
            processing_time=result.processing_time,
            image_shape=result.image_shape,
        )
    boxes = np.asarray([d.bbox for d in detections], dtype=np.float32)
    scores = np.asarray([float(d.confidence) for d in detections], dtype=np.float32)
    xyxy = np.stack(
        (boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]), axis=1
    ).tolist()
    indices = cv2.dnn.NMSBoxes(xyxy, scores.tolist(), 0.0, iou_threshold)
    keep = np.array(indices).flatten().tolist() if len(indices) else []
    return DetectionResult(
        frame_id=result.frame_id,
        timestamp=result.timestamp,
        detections=[detections[i] for i in keep],
        processing_time=result.processing_time,
        image_shape=result.image_shape,
    )


class TiledDetector(DetectorPort):
    """Run the detector on the whole frame and on a grid of zoomed tiles.

    A distant vehicle gets more pixels in a tile than in the full 640 input.
    Boxes from tiles are shifted back to full-frame coordinates, then merged
    with the full-frame boxes by NMS.
    """

    def __init__(self, inner: DetectorPort, tiles: int = 2, iou_threshold: float = 0.6):
        if tiles < 1:
            raise ValueError("tiles must be >= 1")
        self.inner = inner
        self.tiles = int(tiles)
        self.iou_threshold = float(iou_threshold)

    def detect(self, frame: Any) -> DetectionResult:
        base = self.inner.detect(frame)
        if self.tiles == 1:
            return base
        h, w = frame.shape[:2]
        merged = list(base.detections or [])
        for row in range(self.tiles):
            for col in range(self.tiles):
                x0, x1 = col * w // self.tiles, (col + 1) * w // self.tiles
                y0, y1 = row * h // self.tiles, (row + 1) * h // self.tiles
                crop = frame[y0:y1, x0:x1]
                if not crop.size:
                    continue
                for det in self.inner.detect(crop).detections or []:
                    bx1, by1, bx2, by2 = det.bbox
                    box = (bx1 + x0, by1 + y0, bx2 + x0, by2 + y0)
                    merged.append(
                        VehicleDetection(
                            class_id=det.class_id,
                            class_name=det.class_name,
                            confidence=det.confidence,
                            bbox=box,
                            center=((box[0] + box[2]) // 2, (box[1] + box[3]) // 2),
                        )
                    )
        return _merge(base, merged, self.iou_threshold)


class EnsembleDetector(DetectorPort):
    """Run two detectors and merge their boxes with NMS.

    Both registries must share the six-class contract. Boxes keep whichever
    detector produced them, so class ids and names stay consistent.
    """

    def __init__(
        self,
        primary: DetectorPort,
        secondary: DetectorPort,
        iou_threshold: float = 0.6,
    ):
        self.primary = primary
        self.secondary = secondary
        self.iou_threshold = float(iou_threshold)

    def detect(self, frame: Any) -> DetectionResult:
        first = self.primary.detect(frame)
        second = self.secondary.detect(frame)
        merged = list(first.detections or []) + list(second.detections or [])
        return _merge(first, merged, self.iou_threshold)
