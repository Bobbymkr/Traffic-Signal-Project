"""Tiled and ensemble detector contracts (fake inner detectors, no model)."""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_traffic.core.detection.adapters_tiled import (  # noqa: E402
    EnsembleDetector,
    TiledDetector,
)
from adaptive_traffic.core.detection.base import DetectorPort  # noqa: E402
from adaptive_traffic.core.domain import DetectionResult, VehicleDetection  # noqa: E402


class _Fixed(DetectorPort):
    def __init__(self, offset=0):
        self.offset = offset
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        h, w = frame.shape[:2]
        box = (10 + self.offset, 10, 30 + self.offset, 30)
        det = VehicleDetection(0, "car", 0.9, box, (box[0] + 10, 20))
        return DetectionResult(-1, 0.0, [det], 1.0, (h, w))


def _frame():
    return np.zeros((100, 200, 3), dtype=np.uint8)


def test_tiled_detector_shifts_crop_boxes_back():
    inner = _Fixed()
    out = TiledDetector(inner, tiles=2).detect(_frame())
    assert inner.calls == 5  # whole frame + 4 tiles
    assert out.image_shape == (100, 200)
    assert len(out.detections) == 4
    assert all(0 <= v <= (200 if i % 2 == 0 else 100) for i, v in enumerate(out.detections[0].bbox))


def test_single_tile_returns_inner_result_unchanged():
    inner = _Fixed()
    out = TiledDetector(inner, tiles=1).detect(_frame())
    assert inner.calls == 1
    assert out.detections[0].bbox == (10, 10, 30, 30)


def test_ensemble_merges_two_models_without_duplicates():
    out = EnsembleDetector(_Fixed(), _Fixed(), 0.6).detect(_frame())
    assert len(out.detections) == 1
    assert out.detections[0].class_name == "car"
