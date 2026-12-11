"""
ONNX Detection Adapter
CPU/NPU backend — loads models from models/registry/<name>/ via metadata.json.
Works with fp32 and int8-quantized exports from the training pipeline.
"""

import hashlib
import json
from pathlib import Path
from typing import Optional

import numpy as np

from adaptive_traffic.config.city_profile import CityProfile
from adaptive_traffic.core.authority import verify_cosign_bundle
from adaptive_traffic.core.detection.base import DetectorPort
from adaptive_traffic.core.domain import DetectionResult, VehicleDetection
from adaptive_traffic.core.monitoring import observe


def _verify_model_hash(model_path: Path, metadata: dict) -> None:
    """Refuse to load a model whose bytes differ from the registry pin."""
    expected = (metadata.get("sha256_by_file") or {}).get(model_path.name)
    if not expected:
        return
    if not model_path.is_file():
        raise FileNotFoundError(f"Model file not found: {model_path}")
    actual = hashlib.sha256(model_path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError(
            f"model hash mismatch for {model_path.name}: expected {expected}, got {actual}"
        )
    identity = metadata.get("cosign_identity")
    if identity:
        bundle = model_path.parent / (model_path.name + ".bundle")
        if not bundle.is_file():
            raise ValueError(f"cosign bundle missing for {model_path.name}")
        ok, detail = verify_cosign_bundle(
            model_path,
            bundle,
            str(identity),
            str(metadata.get("cosign_oidc_issuer", "https://token.actions.githubusercontent.com")),
        )
        if not ok:
            raise ValueError(f"model signature refused for {model_path.name}: {detail}")


class OnnxDetector(DetectorPort):
    """ONNX Runtime vehicle detector (CPU/NPU providers)"""

    def __init__(
        self,
        model_path: str = "models/registry/india-yolov8n-final/model-int8.onnx",
        metadata_path: Optional[str] = None,
        confidence_threshold: float = 0.5,
        iou_threshold: float = 0.45,
        providers: Optional[list] = None,
        city_profile: Optional[CityProfile] = None,
    ):
        import onnxruntime

        self.model_path = Path(model_path)
        if metadata_path is None:
            metadata_path = str(self.model_path.parent / "metadata.json")
        with open(metadata_path, "r", encoding="utf-8") as f:
            self.metadata = json.load(f)
        _verify_model_hash(self.model_path, self.metadata)
        self.class_names = self.metadata["classes"]
        self.imgsz = self.metadata.get("imgsz", 640)
        self.iou_threshold = iou_threshold
        self.city_profile = city_profile

        # Use city profile for confidence thresholds
        if city_profile:
            self.detection_thresholds = city_profile.detection_thresholds
            self.class_mapping = city_profile.class_mapping
            self.confidence_threshold = confidence_threshold
        else:
            self.detection_thresholds = {}
            self.class_mapping = {}
            self.confidence_threshold = confidence_threshold

        if providers is None:
            available = onnxruntime.get_available_providers()
            providers = [
                p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in available
            ]
        self.session = onnxruntime.InferenceSession(str(self.model_path), providers=providers)
        self.input_name = self.session.get_inputs()[0].name

    @classmethod
    def from_registry(
        cls,
        registry_dir: str,
        # Default False: the static-int8 export shipped 2026-09-13 emits all-zero
        # scores (degenerate scales) — fp32 until a verified int8 lands. Pass
        # prefer_int8=True only with a non-degeneracy check on real frames.
        prefer_int8: bool = False,
        city_profile: Optional[CityProfile] = None,
        **kwargs,
    ) -> "OnnxDetector":
        d = Path(registry_dir)
        model = (
            d / "model-int8.onnx"
            if (prefer_int8 and (d / "model-int8.onnx").exists())
            else d / "model.onnx"
        )
        return cls(
            model_path=str(model),
            metadata_path=str(d / "metadata.json"),
            city_profile=city_profile,
            **kwargs,
        )

    def _get_threshold(self, class_name: str) -> float:
        """Get confidence threshold for a class"""
        return self.detection_thresholds.get(class_name, self.confidence_threshold)

    def _preprocess(self, frame: np.ndarray) -> tuple[np.ndarray, float, int, int]:
        """Letterbox to the model's square input, matching Ultralytics training.

        Returns (blob, scale, pad_x, pad_y) so detect() can map boxes back to
        original-frame pixels. Stretching a 16:9 frame into a square distorts
        every vehicle and loses detections.
        """
        import cv2

        h, w = frame.shape[:2]
        scale = min(self.imgsz / w, self.imgsz / h)
        new_w, new_h = int(round(w * scale)), int(round(h * scale))
        img = cv2.resize(frame, (new_w, new_h))
        pad_x, pad_y = (self.imgsz - new_w) // 2, (self.imgsz - new_h) // 2
        img = cv2.copyMakeBorder(
            img,
            pad_y,
            self.imgsz - new_h - pad_y,
            pad_x,
            self.imgsz - new_w - pad_x,
            cv2.BORDER_CONSTANT,
            value=(114, 114, 114),
        )
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        return np.ascontiguousarray(rgb.transpose(2, 0, 1)[None]), scale, pad_x, pad_y

    @observe("detect")
    def detect(self, frame: np.ndarray) -> DetectionResult:
        import time

        t0 = time.perf_counter()
        blob, scale, pad_x, pad_y = self._preprocess(frame)
        preds = self.session.run(None, {self.input_name: blob})[0][0]
        nc = len(self.class_names)
        if preds.shape[0] == 4 + nc and preds.shape[1] != 4 + nc:
            preds = preds.T  # ultralytics ONNX export layout is (4+nc, N)

        boxes_raw, scores_raw, class_ids = self._decode(preds)
        keep = self._nms(boxes_raw, scores_raw)

        detections = []
        h, w = frame.shape[:2]
        for i in keep:
            cx, cy, bw, bh = boxes_raw[i]
            class_id = int(class_ids[i])
            class_name = self.class_names[class_id]
            confidence = float(scores_raw[i])

            # Use city profile for class mapping if available
            if self.city_profile and self.class_mapping:
                mapped_name = self.class_mapping.get(class_id, class_name)
            else:
                mapped_name = class_name

            threshold = self._get_threshold(mapped_name)
            if confidence < threshold:
                continue

            # Contract: bbox is (x1, y1, x2, y2) in original-frame pixels
            # (same as UltralyticsDetector) — the estimator unpacks corners,
            # so (x, y, w, h) here silently empties every queue downstream.
            x1 = int((cx - bw / 2 - pad_x) / scale)
            y1 = int((cy - bh / 2 - pad_y) / scale)
            x2 = int((cx + bw / 2 - pad_x) / scale)
            y2 = int((cy + bh / 2 - pad_y) / scale)
            detections.append(
                VehicleDetection(
                    class_id=class_id,
                    class_name=mapped_name,
                    confidence=confidence,
                    bbox=(x1, y1, x2, y2),
                    center=((x1 + x2) // 2, (y1 + y2) // 2),
                )
            )

        return DetectionResult(
            frame_id=-1,
            timestamp=t0,
            detections=detections,
            processing_time=time.perf_counter() - t0,
            image_shape=(h, w),
        )

    def _decode(self, preds: np.ndarray):
        # ultralytics ONNX export layout: rows of [cx, cy, w, h, obj_conf?, classes...]
        # v8 export has no objectness: [cx, cy, w, h, nc...] then per-class scores
        if preds.shape[1] == 4 + len(self.class_names):
            boxes_xywh = preds[:, :4]
            class_scores = preds[:, 4:]
            class_ids = class_scores.argmax(axis=1)
            scores = class_scores.max(axis=1)
        elif preds.shape[1] == 5 + len(self.class_names):
            boxes_xywh = preds[:, :4]
            class_scores = preds[:, 5:]
            class_ids = class_scores.argmax(axis=1)
            scores = class_scores.max(axis=1) * preds[:, 4]
        else:
            raise ValueError(
                f"Unexpected ONNX output shape {preds.shape} for {len(self.class_names)} classes"
            )

        # A per-class threshold below the global one must still be reachable.
        # The per-class check in detect() applies the exact class value later.
        floor = min(
            [self.confidence_threshold, *self.detection_thresholds.values()]
            or [self.confidence_threshold]
        )
        mask = scores >= floor
        return boxes_xywh[mask], scores[mask], class_ids[mask]

    def _nms(self, boxes: np.ndarray, scores: np.ndarray) -> list:
        import cv2

        if len(boxes) == 0:
            return []
        xyxy = np.stack(
            [
                boxes[:, 0] - boxes[:, 2] / 2,
                boxes[:, 1] - boxes[:, 3] / 2,
                boxes[:, 0] + boxes[:, 2] / 2,
                boxes[:, 1] + boxes[:, 3] / 2,
            ],
            axis=1,
        ).astype(np.float32)
        indices = cv2.dnn.NMSBoxes(
            xyxy.tolist(),
            scores.astype(np.float32).tolist(),
            score_threshold=0.0,
            nms_threshold=self.iou_threshold,
        )
        return np.array(indices).flatten().tolist()


def create_detector(config: dict, city_profile: Optional[CityProfile] = None) -> OnnxDetector:
    """Build an ONNX detector from device-tier config."""
    if "registry_dir" in config:
        return OnnxDetector.from_registry(
            config["registry_dir"],
            city_profile=city_profile,
            **{
                k: config[k]
                for k in ("prefer_int8", "confidence_threshold", "iou_threshold", "providers")
                if k in config
            },
        )
    return OnnxDetector(
        model_path=config.get("model_path", "models/registry/india-yolov8n-final/model.onnx"),
        confidence_threshold=config.get("confidence_threshold", 0.5),
        iou_threshold=config.get("iou_threshold", 0.45),
        providers=config.get("providers"),
        city_profile=city_profile,
    )
