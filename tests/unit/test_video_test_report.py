"""Tests for the video-test report seam (pure functions, no video decode)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import run_video_test as rvt  # noqa: E402

from adaptive_traffic.ui._cycle import cycle_strip, state_sentence  # noqa: E402

OUTCOME = {
    "detected": 4,
    "queued": 3,
    "injected": {"north": 3},
    "demands": [3, 0],
    "phase": "0_green",
    "mode": "adaptive",
    "greens": {0: 12.0, 1: 30.0},
    "cycle_length": 54.0,
    "actuation": "sent",
    "gate_reason": "ok",
    "stage_ms": {"detect": 120.0, "estimate": 0.4, "decide": 0.2},
}


def test_make_row_keeps_shadow_fields():
    row = rvt.make_row(7, OUTCOME, {"car": 3, "bus": 1})
    assert row["frame"] == 7
    assert row["detected"] == 4
    assert row["greens"] == {"0": 12.0, "1": 30.0}
    assert row["counts_by_class"] == {"car": 3, "bus": 1}
    assert row["would_hold_reason"] == "none"
    assert row["stage_ms"]["detect"] == 120.0


def test_build_verdict_requires_matching_hand_counts(tmp_path):
    rows = [rvt.make_row(0, OUTCOME, {})]
    assert rvt.build_verdict(rows, None, 7.0) is None
    partial = tmp_path / "partial.csv"
    partial.write_text("frame,count\n99,3\n", encoding="utf-8")
    assert rvt.build_verdict(rows, str(partial), 7.0) is None
    full = tmp_path / "full.csv"
    full.write_text("frame,count\nBLR_1651660052.1477683_frame0.jpg,3\n", encoding="utf-8")
    verdict = rvt.build_verdict(rows, str(full), 7.0)
    assert verdict is not None
    assert verdict["queue_rmse"] == 0.0
    assert verdict["starvation_violations"] == 0
    assert verdict["verdict"] in {"DEPLOY_CANDIDATE", "INCONCLUSIVE", "HOLD"}


def test_build_report_reports_not_checked_without_ground_truth():
    rows = [rvt.make_row(0, OUTCOME, {"car": 3})]
    summary = {"frames_sampled": 1, "total_detections": 4, "avg_detect_ms": 120.0}
    text = rvt.build_report(rows, summary, "mumbai", "clip.mp4", None)
    assert "not checked" in text
    assert "P1=12.0" in text
    assert "| 0 | 4 | 3 |" in text
    assert "clip.mp4" in text


def test_build_report_shows_detection_check_when_labels_supplied():
    rows = [rvt.make_row(0, OUTCOME, {"car": 3})]
    summary = {"frames_sampled": 1, "total_detections": 4}
    check = {
        "tp": 3,
        "fp": 1,
        "fn": 0,
        "gt": 3,
        "pred": 4,
        "frames": 1,
        "recall": 1.0,
        "precision": 0.75,
        "labels_dir": "data/trafficcam/labels/val",
    }
    text = rvt.build_report(rows, summary, "mumbai", "clip.mp4", None, check)
    assert "Matched **3 of 3**" in text
    assert "recall 1.000" in text
    assert "not only the queue zone" in text


def test_explain_green_uses_class_headways():
    from adaptive_traffic.core.control.policies import HeadwayTable

    text = rvt.explain_green({"car": 3, "two_wheeler": 2}, HeadwayTable(), 2.0)
    assert "2s startup" in text
    assert "3 car x 2s" in text
    assert "2 two_wheeler x 1s" in text
    assert "10.0s before cap" in text


def test_cycle_strip_names_phases_and_shows_approved_plan():
    html = cycle_strip(
        {0: 12.0, 1: 30.0},
        54.0,
        5.0,
        2.0,
        "0_green",
        accepted=False,
        approved={0: 20.0, 1: 25.0},
        group_names={0: "NS", 1: "EW"},
    )
    assert "NS  12.0s" in html
    assert "EW  30.0s" in html
    assert "Approved plan still on the controller" in html
    assert "held" in html


def test_cycle_strip_shows_held_state_and_escapes_text():
    html = cycle_strip({0: 12.0, 1: 30.0}, 54.0, 5.0, 2.0, "<script>", accepted=False)
    assert "P1" in html
    assert "held" in html
    assert "&lt;script&gt;" not in html  # phase is only used as an index, never rendered
    assert "cycle 54.0s" in html


def test_state_sentence_is_plain_words():
    assert "mock controller" in state_sentence("sent", "ok")
    assert "held" in state_sentence("held", "unchanged")
    assert "failed" in state_sentence("failed", "set_failed")
