"""
Vehicle detection endpoints
"""

import io
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from adaptive_traffic.config.device_tier import REPO, read_tier
from adaptive_traffic.core.detection.base import DetectorPort

router = APIRouter()


class DetectionResult(BaseModel):
    class_id: int
    class_name: str
    confidence: float
    bbox: list[int]  # [x1, y1, x2, y2]
    center: list[int]
    track_id: int | None = None


class DetectionResponse(BaseModel):
    frame_id: int
    camera_id: str | None = None
    timestamp: str
    detections: list[DetectionResult]
    processing_time: float
    counts_by_class: dict[str, int]
    counts_by_direction: dict[str, dict[str, int]] | None = None


class CameraConfig(BaseModel):
    camera_id: str
    intersection_id: str
    direction: str
    roi_polygons: dict[str, list[list[int]]] | None = None
    enabled: bool = True


# In-memory storage
cameras_db: dict[str, CameraConfig] = {}
detection_history: list[DetectionResponse] = []
_detector_instance: DetectorPort | None = None

MAX_IMAGE_PIXELS = 20_000_000
_RATE_LIMIT = 180
_RATE_WINDOW_S = 60.0
_rate_buckets: dict[str, tuple[float, int]] = {}


def _rate_allow(key: str, cost: int = 1, now: float | None = None) -> bool:
    """Fixed-window per-client limiter for expensive inference endpoints."""
    current = time.monotonic() if now is None else now
    start, count = _rate_buckets.get(key, (current, 0))
    if current - start >= _RATE_WINDOW_S:
        start, count = current, 0
    if count + cost > _RATE_LIMIT:
        _rate_buckets[key] = (start, count)
        return False
    _rate_buckets[key] = (start, count + cost)
    return True


def _client_key(request: Request | None) -> str:
    if request is not None and request.client is not None:
        return request.client.host
    return "unknown"


def _resolve_detector_config() -> dict:
    _, cfg = read_tier()
    for key in ("registry_dir", "model_path", "trt_cache_dir"):
        val = cfg.get(key)
        if val and not Path(val).is_absolute():
            candidate = REPO / val
            if candidate.exists() or key == "trt_cache_dir":
                cfg[key] = str(candidate)
    return cfg


def get_detector() -> DetectorPort:
    """Lazily initialize and cache the configured vehicle detector."""
    global _detector_instance
    if _detector_instance is None:
        cfg = _resolve_detector_config()
        try:
            _detector_instance = DetectorPort.create(cfg)
        except (ImportError, FileNotFoundError, ValueError, RuntimeError) as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Detection model unavailable: {exc}",
            ) from exc
    return _detector_instance


def _decode_image(raw_bytes: bytes) -> np.ndarray:
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty")
    # Reject decompression bombs by header dimensions before full decode.
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw_bytes)) as probe:
            width, height = probe.size
        if width * height > MAX_IMAGE_PIXELS:
            raise HTTPException(status_code=413, detail="Uploaded image dimensions exceed limit")
    except HTTPException:
        raise
    except Exception:
        pass  # fall through to cv2, which reports undecodable input below
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    try:
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    except cv2.error as exc:
        raise HTTPException(status_code=400, detail="Could not decode uploaded image") from exc
    if frame is None:
        raise HTTPException(status_code=400, detail="Could not decode uploaded image")
    if frame.shape[0] * frame.shape[1] > MAX_IMAGE_PIXELS:
        raise HTTPException(status_code=413, detail="Uploaded image dimensions exceed limit")
    return frame


def _run_single_detection(
    raw_bytes: bytes,
    camera_id: str,
    frame_id: int,
    detector: DetectorPort,
) -> DetectionResponse:
    frame = _decode_image(raw_bytes)
    t0 = time.perf_counter()
    raw = detector.detect(frame)
    elapsed = time.perf_counter() - t0

    dets = raw.detections if hasattr(raw, "detections") else raw
    results: list[DetectionResult] = []
    counts_by_class: dict[str, int] = {}
    for det in dets:
        bbox = [int(round(v)) for v in det.bbox]
        center = [int(round(v)) for v in det.center]
        results.append(
            DetectionResult(
                class_id=int(det.class_id),
                class_name=str(det.class_name),
                confidence=float(det.confidence),
                bbox=bbox,
                center=center,
                track_id=getattr(det, "track_id", None),
            )
        )
        counts_by_class[det.class_name] = counts_by_class.get(det.class_name, 0) + 1

    response = DetectionResponse(
        frame_id=frame_id,
        camera_id=camera_id,
        timestamp=datetime.now(timezone.utc).isoformat(),
        detections=results,
        processing_time=round(elapsed, 6),
        counts_by_class=counts_by_class,
    )
    detection_history.append(response)
    if len(detection_history) > 1000:
        detection_history.pop(0)
    return response


@router.post("/detect", response_model=DetectionResponse)
async def detect_vehicles(
    request: Request,
    file: UploadFile = File(...),
    camera_id: str = Form(...),
    frame_id: int = Form(...),
    roi_config: str | None = Form(None),
):
    """Detect vehicles in uploaded image using configured DetectorPort."""
    _ = roi_config
    if not _rate_allow(_client_key(request)):
        raise HTTPException(status_code=429, detail="Detection rate limit exceeded")
    detector = get_detector()
    raw_bytes = await file.read()
    return _run_single_detection(
        raw_bytes, camera_id=camera_id, frame_id=frame_id, detector=detector
    )


@router.post("/detect/batch", response_model=list[DetectionResponse])
async def detect_batch(
    request: Request, files: list[UploadFile] = File(...), camera_id: str = Form(...)
):
    """Detect vehicles in batch of images using configured DetectorPort."""
    if not _rate_allow(_client_key(request), cost=len(files)):
        raise HTTPException(status_code=429, detail="Detection rate limit exceeded")
    detector = get_detector()
    results = []
    for i, file in enumerate(files):
        raw_bytes = await file.read()
        results.append(
            _run_single_detection(raw_bytes, camera_id=camera_id, frame_id=i, detector=detector)
        )
    return results


@router.get("/history", response_model=list[DetectionResponse])
async def get_detection_history(camera_id: str | None = None, limit: int = 100, offset: int = 0):
    """Get detection history (most recent first), optionally filtered by camera_id."""
    history = detection_history[::-1]
    if camera_id is not None:
        history = [item for item in history if item.camera_id == camera_id]
    return history[offset : offset + limit]


@router.get("/counts/{camera_id}")
async def get_vehicle_counts(camera_id: str, window_minutes: int = 5):
    """Aggregate recorded vehicle counts for camera_id within window_minutes."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=window_minutes)
    counts_by_class: dict[str, int] = {}
    frames_matched = 0
    for item in detection_history:
        if item.camera_id != camera_id:
            continue
        try:
            ts = datetime.fromisoformat(item.timestamp)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if ts >= cutoff:
            frames_matched += 1
            for cls_name, count in item.counts_by_class.items():
                counts_by_class[cls_name] = counts_by_class.get(cls_name, 0) + count

    return {
        "camera_id": camera_id,
        "window_minutes": window_minutes,
        "frames_counted": frames_matched,
        "counts_by_class": counts_by_class,
        "counts_by_direction": {},
        "total": sum(counts_by_class.values()),
        "timestamp": now.isoformat(),
    }


# Camera management
@router.post("/cameras/", response_model=CameraConfig)
async def register_camera(camera: CameraConfig):
    """Register a new camera"""
    cameras_db[camera.camera_id] = camera
    return camera


@router.get("/cameras/", response_model=list[CameraConfig])
async def list_cameras():
    """List all registered cameras"""
    return list(cameras_db.values())


@router.get("/cameras/{camera_id}", response_model=CameraConfig)
async def get_camera(camera_id: str):
    """Get camera configuration"""
    if camera_id not in cameras_db:
        raise HTTPException(status_code=404, detail="Camera not found")
    return cameras_db[camera_id]


@router.put("/cameras/{camera_id}", response_model=CameraConfig)
async def update_camera(camera_id: str, camera: CameraConfig):
    """Update camera configuration"""
    if camera_id not in cameras_db:
        raise HTTPException(status_code=404, detail="Camera not found")
    cameras_db[camera_id] = camera
    return camera


@router.delete("/cameras/{camera_id}")
async def delete_camera(camera_id: str):
    """Delete camera"""
    if camera_id not in cameras_db:
        raise HTTPException(status_code=404, detail="Camera not found")
    del cameras_db[camera_id]
    return {"message": "Camera deleted"}
