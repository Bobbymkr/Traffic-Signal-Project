"""Shared detection scoring helpers (YOLO labels vs model boxes).

Class-agnostic by design: a correct box of the wrong class still counts as a
hit. That is a deliberate first pass — it measures whether the model *found*
the vehicle. Class-aware scoring is reported separately.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Sequence

MATCHER_VERSION = 1

# (class_id, x1, y1, x2, y2)
Box = tuple[int, int, int, int, int]


def read_yolo_boxes(label_path: str | Path, image_shape: Sequence[int]) -> list[Box]:
    """Read YOLO `class cx cy w h` rows into pixel boxes."""
    path = Path(label_path)
    if not path.is_file():
        return []
    h, w = int(image_shape[0]), int(image_shape[1])
    boxes: list[Box] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            cls = int(float(parts[0]))
            cx, cy, bw, bh = (float(v) for v in parts[1:5])
        except ValueError:
            continue
        x1, y1 = int((cx - bw / 2) * w), int((cy - bh / 2) * h)
        x2, y2 = int((cx + bw / 2) * w), int((cy + bh / 2) * h)
        boxes.append((cls, x1, y1, x2, y2))
    return boxes


def pred_boxes(detections: Iterable[Any]) -> list[Box]:
    """Model detections -> the same box shape as read_yolo_boxes."""
    out: list[Box] = []
    for det in detections:
        bbox = getattr(det, "bbox", None)
        if not bbox or len(bbox) != 4:
            continue
        x1, y1, x2, y2 = (int(v) for v in bbox)
        out.append((int(getattr(det, "class_id", -1)), x1, y1, x2, y2))
    return out


def box_iou(a: Sequence[int], b: Sequence[int]) -> float:
    """IoU of two xyxy boxes; class ids are ignored."""
    x = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = x * y
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    return inter / max(area_a + area_b - inter, 1e-9)


def match_boxes(
    predicted: Sequence[Box], labelled: Sequence[Box], iou_limit: float = 0.5
) -> list[tuple[int, int]]:
    """Greedy one-to-one matches, highest IoU first. Returns (pred_idx, gt_idx)."""
    candidates = []
    for pi, pred in enumerate(predicted):
        for gi, gt in enumerate(labelled):
            overlap = box_iou(pred[1:], gt[1:])
            if overlap >= iou_limit:
                candidates.append((overlap, pi, gi))
    candidates.sort(key=lambda row: row[0], reverse=True)
    used_pred: set[int] = set()
    used_gt: set[int] = set()
    matches: list[tuple[int, int]] = []
    for _, pi, gi in candidates:
        if pi in used_pred or gi in used_gt:
            continue
        used_pred.add(pi)
        used_gt.add(gi)
        matches.append((pi, gi))
    return matches


def score_frame(
    predicted: Sequence[Box], labelled: Sequence[Box], iou_limit: float = 0.5
) -> dict[str, float | int]:
    """tp/fp/fn, recall and precision for one frame."""
    matches = match_boxes(predicted, labelled, iou_limit)
    tp = len(matches)
    fp = len(predicted) - tp
    fn = len(labelled) - tp
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "recall": round(tp / len(labelled), 4) if labelled else 0.0,
        "precision": round(tp / len(predicted), 4) if predicted else 0.0,
    }
