"""Tests for RobustnessEvaluator wiring and legacy UI cleanup."""

from pathlib import Path

from adaptive_traffic.config.city_profiles import get_city_profile
from adaptive_traffic.core.analytics.robustness_eval import RobustnessEvaluator
from adaptive_traffic.core.control.controllers import WebsterController

REPO = Path(__file__).resolve().parents[2]


def test_robustness_evaluator_runs_controller_without_malformed_timing_keys():
    profile = get_city_profile("bangalore")
    evaluator = RobustnessEvaluator(profile)
    controller = WebsterController({})
    results = evaluator.evaluate(
        controller,
        {"seed": 42, "intersections": [{"id": "rob-1"}]},
        steps=100,
    )
    assert len(results) == 4
    summary = evaluator.get_summary(results)
    assert summary["num_scenarios"] == 4


def test_dead_legacy_ui_removed_and_footer_links_updated():
    assert not (REPO / "src" / "ui").exists()
    app_text = (REPO / "src" / "adaptive_traffic" / "ui" / "app.py").read_text(encoding="utf-8")
    assert "SGP-IV" not in app_text
    assert "Bobbymkr/Traffic-Signal-Project" in app_text
