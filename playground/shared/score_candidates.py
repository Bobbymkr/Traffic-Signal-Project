"""Score an experiment JSONL with the shared, versioned matcher.

This is the only comparison path for playground experiments: same labels,
same greedy one-to-one IoU matching, same class contract as the canonical
registries.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
from aliases import SIX, VEHICLE_ALIASES
from detection_score import MATCHER_VERSION, match_boxes, read_yolo_boxes, score_frame

CLASS_ID_TO_KEY = {
    0: "car",
    1: "two_wheeler",
    2: "bus",
    3: "truck",
    4: "cycle",
    5: "autorickshaw",
}


def score_candidate_jsonl(
    path: Path, frames_dir: Path, labels_dir: Path, max_frames: int, iou: float, label: str
) -> dict[str, Any]:
    """Score a probe JSONL using the same matcher as the ONNX registries."""
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    paths = sorted(frames_dir.glob("*.jpg"))
    if max_frames:
        paths = paths[:max_frames]
    totals = {
        "tp": 0,
        "fp": 0,
        "fn": 0,
        "frames": 0,
        "gt": 0,
        "pred": 0,
        "class_correct": 0,
        "extra_objects": 0,
    }
    for row in rows:
        idx = int(row.get("frame", -1))
        if idx < 0 or idx >= len(paths):
            continue
        frame = cv2.imread(str(paths[idx]))
        if frame is None:
            continue
        h, w = frame.shape[:2]
        labelled = read_yolo_boxes(labels_dir / f"{paths[idx].stem}.txt", frame.shape)

        objects = row.get("objects", []) or []
        # Re-apply the shared alias table so synonym fixes need no re-run.
        for obj in objects:
            key = VEHICLE_ALIASES.get(str(obj.get("name", "")).lower())
            obj["key"] = key
            obj["in_contract"] = key in SIX
        totals["extra_objects"] += sum(1 for obj in objects if not obj["in_contract"])
        keeping = [obj for obj in objects if obj["in_contract"]]

        boxes, keys = [], []
        for obj in keeping:
            x1, y1, x2, y2 = (float(v) for v in obj.get("bbox_1000", [0, 0, 0, 0]))
            boxes.append(
                (
                    -1,
                    int(x1 * w / 1000),
                    int(y1 * h / 1000),
                    int(x2 * w / 1000),
                    int(y2 * h / 1000),
                )
            )
            keys.append(obj.get("key", ""))

        frame_score = score_frame(boxes, labelled, iou)
        for key in ("tp", "fp", "fn"):
            totals[key] += int(frame_score[key])
        totals["frames"] += 1
        totals["gt"] += len(labelled)
        totals["pred"] += len(boxes)
        for pi, gi in match_boxes(boxes, labelled, iou):
            expected = CLASS_ID_TO_KEY.get(labelled[gi][0], "")
            if keys[pi] == expected:
                totals["class_correct"] += 1

    totals["recall"] = round(totals["tp"] / totals["gt"], 4) if totals["gt"] else 0.0
    totals["precision"] = round(totals["tp"] / totals["pred"], 4) if totals["pred"] else 0.0
    totals["class_accuracy"] = (
        round(totals["class_correct"] / totals["tp"], 4) if totals["tp"] else 0.0
    )
    totals["registry"] = label
    totals["iou"] = iou
    totals["matcher_version"] = MATCHER_VERSION
    return totals
