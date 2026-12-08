"""Spend Colab T4 time only when measurement says detection is the problem.

Input is the Phase-3 shadow verdict (and optionally a queue RMSE). The gate
keeps the training decision reproducible and refuses to spend GPU time on a
blind camera, missing hand counts, or a policy bug.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional


def _out(decision: str, reason: str, next_steps: list[str]) -> dict[str, Any]:
    return {"decision": decision, "reason": reason, "next_steps": next_steps}


def decide_training(
    shadow: Optional[Mapping[str, Any]], queue_rmse: Optional[float] = None
) -> dict[str, Any]:
    """Map shadow evidence to one of six reproducible decisions."""
    if shadow is None:
        return _out(
            "MEASURE_FIRST",
            "no shadow run available",
            ["python scripts/run_shadow.py --frames-dir <dir> --gt-csv <hand_counts.csv>"],
        )
    if shadow.get("blind") or shadow.get("verdict") == "INCONCLUSIVE":
        return _out(
            "FIX_SOURCE_FIRST",
            "detector is blind on this source; threshold/model changes cannot be judged",
            ["fix camera geometry/calibration or capture real footage", "rerun shadow mode"],
        )

    reasons = list(shadow.get("reasons") or [])
    if any("starvation" in reason for reason in reasons):
        return _out(
            "FIX_POLICY_NOT_MODEL",
            "an approach is starved; this is timing logic, not detection quality",
            ["inspect discharge headways / min-green bounds", "do not fine-tune the detector"],
        )
    # An explicit RMSE override is assumed to come from a hand-counted score_queue run.
    if queue_rmse is None:
        queue_rmse = shadow.get("queue_rmse")
    if "hand_counts_required" in reasons and queue_rmse is None:
        return _out(
            "MEASURE_FIRST",
            "hand counts are required before a detector claim can be made",
            ["hand-count 50 frames per TESTING_DOCUMENTATION.md", "rerun score_queue.py"],
        )

    if queue_rmse is not None and float(queue_rmse) > 0.5:
        return _out(
            "FINE_TUNE_T4",
            f"non-blind detector with queue RMSE {queue_rmse} > 0.5",
            [
                "try staged models/registry/india-yolov8n-trafficcam first (zero training)",
                "fine-tune YOLOv8n from india-yolov8n-final on a T4 with site footage",
                "export ONNX opset17 + metadata, promote only past the -0.02 mAP50 gate",
                "keep prefer_int8=false until a non-degeneracy check passes",
            ],
        )
    if shadow.get("verdict") == "DEPLOY_CANDIDATE":
        return _out(
            "NO_TRAINING_NEEDED",
            "non-blind detector, queue RMSE within 0.5, no starved approach",
            ["proceed to a bounded operator lease", "keep collecting shadow hours"],
        )
    return _out(
        "MEASURE_FIRST",
        f"shadow verdict {shadow.get('verdict')} has no measurable detector gap",
        ["inspect shadow reasons", "collect more hand-counted frames"],
    )
