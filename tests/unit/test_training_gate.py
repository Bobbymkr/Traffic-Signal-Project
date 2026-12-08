"""T4 spend gate: measurement first, training only for a real detector gap."""

from adaptive_traffic.core.training_gate import decide_training


def test_no_shadow_run_means_measure_first():
    assert decide_training(None)["decision"] == "MEASURE_FIRST"


def test_blind_source_is_fixed_before_training():
    out = decide_training({"verdict": "INCONCLUSIVE", "blind": True, "reasons": ["detector_blind"]})
    assert out["decision"] == "FIX_SOURCE_FIRST"
    assert any("rerun shadow" in step for step in out["next_steps"])


def test_missing_hand_counts_means_measure_first():
    out = decide_training({"verdict": "HOLD", "reasons": ["hand_counts_required"]})
    assert out["decision"] == "MEASURE_FIRST"


def test_explicit_hand_counted_rmse_overrides_missing_shadow_gt():
    out = decide_training(
        {"verdict": "HOLD", "reasons": ["hand_counts_required"]}, queue_rmse=0.9
    )
    assert out["decision"] == "FINE_TUNE_T4"


def test_starvation_is_a_policy_bug_not_a_model_bug():
    out = decide_training({"verdict": "HOLD", "reasons": ["starvation_violations=2"]})
    assert out["decision"] == "FIX_POLICY_NOT_MODEL"


def test_non_blind_high_rmse_justifies_fine_tuning():
    out = decide_training(
        {"verdict": "HOLD", "reasons": ["queue_rmse=0.9>0.5"], "queue_rmse": 0.9}
    )
    assert out["decision"] == "FINE_TUNE_T4"
    assert any("trafficcam" in step for step in out["next_steps"])


def test_clean_shadow_needs_no_training():
    out = decide_training(
        {"verdict": "DEPLOY_CANDIDATE", "blind": False, "queue_rmse": 0.2, "reasons": []}
    )
    assert out["decision"] == "NO_TRAINING_NEEDED"
