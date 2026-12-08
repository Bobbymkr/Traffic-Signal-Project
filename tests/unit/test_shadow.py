"""Shadow verdict gate: non-blind, hand-count RMSE, no starved approach."""

from adaptive_traffic.core.shadow import summarize


def _row(*, detected=4, queued=4, demand=4, green=20.0, hold="none"):
    return {
        "detected": detected,
        "queued": queued,
        "demands": [demand, 0],
        "greens": {0: green, 1: 30.0},
        "would_hold_reason": hold,
    }


def test_blind_run_is_inconclusive_even_with_ground_truth():
    out = summarize([_row(detected=0, queued=0)], [3])

    assert out["blind"] is True
    assert out["verdict"] == "INCONCLUSIVE"
    assert "detector_blind" in out["reasons"]


def test_queue_rmse_above_limit_holds():
    out = summarize([_row(queued=4), _row(queued=5)], [1, 1])

    assert out["queue_rmse"] > 0.5
    assert out["verdict"] == "HOLD"
    assert any("queue_rmse" in r for r in out["reasons"])


def test_starved_approach_holds():
    out = summarize([_row(demand=3, green=2.0)])

    assert out["starvation_violations"] == 1
    assert out["verdict"] == "HOLD"


def test_clean_run_with_hand_counts_is_candidate():
    rows = [_row(hold="no_detections"), _row()]
    out = summarize(rows, [4, 4])

    assert out["queue_rmse"] == 0.0
    assert out["would_have_held"] == 1
    assert out["verdict"] == "DEPLOY_CANDIDATE"
    assert out["reasons"] == []


def test_no_hand_counts_cannot_promote():
    assert summarize([_row()])["verdict"] == "HOLD"
