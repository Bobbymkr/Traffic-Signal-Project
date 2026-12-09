"""Integration tests for real vehicle detection API routes."""

from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from adaptive_traffic.api.main import app
from adaptive_traffic.api.routes import detection as detection_routes
from adaptive_traffic.core.domain import DetectionResult as DomainDetectionResult
from adaptive_traffic.core.domain import VehicleDetection


class _StubDetector:
    def detect(self, frame: np.ndarray) -> DomainDetectionResult:
        h, w = frame.shape[:2]
        return DomainDetectionResult(
            frame_id=0,
            timestamp=0.0,
            detections=[
                VehicleDetection(
                    class_id=0,
                    class_name="car",
                    confidence=0.91,
                    bbox=(10, 10, min(80, w - 1), min(80, h - 1)),
                    center=(45, 45),
                ),
                VehicleDetection(
                    class_id=1,
                    class_name="auto",
                    confidence=0.84,
                    bbox=(90, 20, min(140, w - 1), min(90, h - 1)),
                    center=(115, 55),
                ),
            ],
            processing_time=0.001,
            image_shape=(h, w),
        )


def _png_bytes(width: int = 160, height: int = 120) -> bytes:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


@pytest.fixture(autouse=True)
def _reset_detection_state(monkeypatch):
    detection_routes.detection_history.clear()
    monkeypatch.setattr(detection_routes, "_detector_instance", None)
    yield
    detection_routes.detection_history.clear()


def test_detect_runs_configured_detector_and_records_history(monkeypatch):
    monkeypatch.setattr(detection_routes, "get_detector", lambda: _StubDetector())
    client = TestClient(app)

    resp = client.post(
        "/api/v1/detection/detect",
        files={"file": ("frame.png", _png_bytes(), "image/png")},
        data={"camera_id": "cam_north", "frame_id": "7"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["frame_id"] == 7
    assert body["camera_id"] == "cam_north"
    assert body["counts_by_class"] == {"car": 1, "auto": 1}
    assert len(body["detections"]) == 2
    assert body["processing_time"] >= 0.0

    hist = client.get("/api/v1/detection/history", params={"camera_id": "cam_north"})
    assert hist.status_code == 200
    assert len(hist.json()) == 1
    assert hist.json()[0]["frame_id"] == 7

    other = client.get("/api/v1/detection/history", params={"camera_id": "cam_other"})
    assert other.status_code == 200
    assert other.json() == []

    counts = client.get("/api/v1/detection/counts/cam_north")
    assert counts.status_code == 200
    assert counts.json()["total"] == 2
    assert counts.json()["counts_by_class"] == {"car": 1, "auto": 1}


def test_detect_batch_and_rejects_corrupt_image(monkeypatch):
    monkeypatch.setattr(detection_routes, "get_detector", lambda: _StubDetector())
    client = TestClient(app)

    bad = client.post(
        "/api/v1/detection/detect",
        files={"file": ("bad.png", b"not-an-image", "image/png")},
        data={"camera_id": "cam_1", "frame_id": "0"},
    )
    assert bad.status_code == 400

    batch = client.post(
        "/api/v1/detection/detect/batch",
        files=[
            ("files", ("a.png", _png_bytes(), "image/png")),
            ("files", ("b.png", _png_bytes(), "image/png")),
        ],
        data={"camera_id": "cam_batch"},
    )
    assert batch.status_code == 200
    items = batch.json()
    assert len(items) == 2
    assert [it["frame_id"] for it in items] == [0, 1]
    assert items[0]["camera_id"] == "cam_batch"


def test_detect_real_onnx_registry_smoke():
    repo = Path(__file__).resolve().parents[2]
    model = repo / "models" / "registry" / "india-yolov8n-final" / "model.onnx"
    if not model.exists():
        pytest.skip("ONNX registry model not present")

    val_dir = repo / "data" / "trafficcam" / "images" / "val"
    frames = sorted(val_dir.glob("*.jpg")) if val_dir.is_dir() else []
    payload = frames[0].read_bytes() if frames else _png_bytes(640, 480)
    filename = frames[0].name if frames else "blank.png"

    client = TestClient(app)
    resp = client.post(
        "/api/v1/detection/detect",
        files={"file": (filename, payload, "image/jpeg")},
        data={"camera_id": "real_smoke", "frame_id": "1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["detections"], list)
    if frames:
        assert body["counts_by_class"]  # real TrafficCAM frame should yield detections


def test_oversized_upload_rejected_before_decode():
    client = TestClient(app)
    resp = client.post(
        "/api/v1/detection/detect",
        files={"file": ("big.jpg", b"x" * (9 * 1024 * 1024), "image/jpeg")},
        data={"camera_id": "limit", "frame_id": "1"},
    )
    assert resp.status_code == 413


def test_batch_file_count_limit():
    client = TestClient(app)
    resp = client.post(
        "/api/v1/detection/detect/batch",
        files=[("files", (f"f{i}.png", _png_bytes(), "image/png")) for i in range(9)],
        data={"camera_id": "limit"},
    )
    assert resp.status_code == 400
