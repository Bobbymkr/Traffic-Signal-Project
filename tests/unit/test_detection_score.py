"""Tests for the shared detection scoring helpers."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "playground" / "shared"))

from detection_score import (  # noqa: E402
    box_iou,
    match_boxes,
    pred_boxes,
    read_yolo_boxes,
    score_frame,
)


def test_read_yolo_boxes_scales_to_pixels(tmp_path):
    label = tmp_path / "frame0.txt"
    label.write_text("0 0.5 0.5 0.25 0.5\n5 0.25 0.25 0.1 0.2\n", encoding="utf-8")
    boxes = read_yolo_boxes(label, (1080, 1920))
    assert boxes[0][0] == 0
    assert boxes[0][1:3] == (720, 270)
    assert boxes[0][3:] == (1200, 810)
    assert len(boxes) == 2


def test_match_boxes_is_one_to_one_and_prefers_highest_iou():
    pred = [(0, 0, 0, 10, 10), (0, 8, 8, 18, 18)]
    gt = [(0, 0, 0, 10, 10)]
    assert match_boxes(pred, gt, 0.5) == [(0, 0)]
    assert box_iou(pred[0][1:], gt[0][1:]) == 1.0


def test_score_frame_counts_fp_fn_and_handles_empty():
    pred = [(0, 0, 0, 10, 10), (0, 50, 50, 60, 60)]
    gt = [(0, 0, 0, 10, 10), (0, 20, 20, 30, 30)]
    result = score_frame(pred, gt, 0.5)
    assert result["tp"] == 1
    assert result["fp"] == 1
    assert result["fn"] == 1
    assert result["recall"] == 0.5
    assert result["precision"] == 0.5
    assert score_frame([], [])["recall"] == 0.0


def test_pred_boxes_accepts_detection_objects():
    class Det:
        class_id = 4
        bbox = (1, 2, 3, 4)

    assert pred_boxes([Det()]) == [(4, 1, 2, 3, 4)]
