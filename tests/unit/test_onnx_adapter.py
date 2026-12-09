"""Regression tests for OnnxDetector export-layout handling.

Locks in a real bug from the first trained-artifact run: ultralytics ONNX
export emits (1, 4+nc, N); the adapter assumed (N, 4+nc) and raised
"Unexpected ONNX output shape (10, 8400) for 6 classes".
"""

import numpy as np
import pytest

from adaptive_traffic.core.detection.adapters_onnx import OnnxDetector, _verify_model_hash

CLASSES = ["car", "motorcycle", "bus", "truck", "bicycle", "auto"]


def _detector():
    det = OnnxDetector.__new__(OnnxDetector)
    det.class_names = CLASSES
    det.imgsz = 640
    det.confidence_threshold = 0.5
    det.iou_threshold = 0.45
    det.detection_thresholds = {}
    det.city_profile = None
    det.class_mapping = {}
    return det


def _export_layout_row():
    """One hot 'auto' detection in (4+nc,) column form: cx,cy,w,h + 6 scores."""
    col = np.zeros(10, dtype=np.float32)
    col[:4] = [320.0, 320.0, 100.0, 100.0]
    col[4 + 5] = 0.9  # class 5 == auto
    return col


def test_decode_native_layout():
    det = _detector()
    preds = np.zeros((3, 10), dtype=np.float32)
    preds[0] = _export_layout_row()
    boxes, scores, ids = det._decode(preds)
    assert len(boxes) == 1
    assert int(ids[0]) == 5
    assert scores[0] == pytest.approx(0.9)


def test_detect_transposes_export_layout():
    det = _detector()
    out = np.zeros((1, 10, 8400), dtype=np.float32)
    out[0, :, 0] = _export_layout_row()

    class FakeSession:
        def run(self, _outputs, _inputs):
            return [out]

    det.session = FakeSession()
    det.input_name = "images"

    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    res = det.detect(frame)
    assert len(res.detections) == 1
    assert res.detections[0].class_name == "auto"


def test_detect_emits_xyxy_corners_like_ultralytics():
    """Contract: bbox is (x1, y1, x2, y2). The estimator unpacks corners, so
    an (x, y, w, h) box here silently empties every queue downstream."""
    det = _detector()
    out = np.zeros((1, 10, 8400), dtype=np.float32)
    out[0, :, 0] = _export_layout_row()  # cx=320, cy=320, w=h=100

    class FakeSession:
        def run(self, _outputs, _inputs):
            return [out]

    det.session = FakeSession()
    det.input_name = "images"

    frame = np.zeros((480, 640, 3), dtype=np.uint8)  # letterbox: scale=1, pad_y=80
    (d,) = det.detect(frame).detections
    assert d.bbox == (270, 190, 370, 290)
    assert d.center == (320, 240)
    x1, y1, x2, y2 = d.bbox
    assert x2 > x1 and y2 > y1  # corners, not (x, y, w, h)


def test_preprocess_letterboxes_instead_of_stretching():
    det = _detector()
    blob, scale, pad_x, pad_y = det._preprocess(np.zeros((480, 640, 3), dtype=np.uint8))
    assert blob.shape == (1, 3, 640, 640)
    assert scale == 1.0
    assert (pad_x, pad_y) == (0, 80)
    # Ultralytics pads with grey 114; a stretched frame would have no grey band.
    assert blob[0, :, 0, 320].mean() == pytest.approx(114 / 255, abs=0.01)


def test_per_class_threshold_below_global_is_reachable():
    """A bicycle at 0.40 must survive decode when its own threshold is 0.35."""
    det = _detector()
    det.confidence_threshold = 0.5
    det.detection_thresholds = {"bicycle": 0.35}
    row = np.zeros(10, dtype=np.float32)
    row[:4] = [320.0, 320.0, 100.0, 100.0]
    row[4 + 4] = 0.4  # class 4 == bicycle
    boxes, scores, ids = det._decode(np.array([row]))
    assert len(boxes) == 1 and int(ids[0]) == 4 and scores[0] == pytest.approx(0.4)

    det.detection_thresholds = {}
    boxes, _, _ = det._decode(np.array([row]))
    assert len(boxes) == 0


def test_registry_hash_pin_rejects_swapped_model(tmp_path):
    import hashlib

    model = tmp_path / "model.onnx"
    model.write_bytes(b"canonical weights")
    pin = hashlib.sha256(b"canonical weights").hexdigest()
    meta = {"sha256_by_file": {"model.onnx": pin}}

    _verify_model_hash(model, meta)  # clean load

    model.write_bytes(b"tampered weights")
    with pytest.raises(ValueError, match="hash mismatch"):
        _verify_model_hash(model, meta)
