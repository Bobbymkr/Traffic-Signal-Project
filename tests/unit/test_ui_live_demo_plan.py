"""Live-demo simulated junction: production ceiling, arbitrary N approaches.

The demo helper feeds vehicles/min sliders through the real closed-loop
decide path, so per-group ceilings must satisfy the DemandShareCap bounds
for every junction size.
"""

import pytest

from adaptive_traffic.config.city_profile import get_city_profile
from adaptive_traffic.ui.views.live_demo import _approach_names, _demo_plan


@pytest.mark.parametrize("n", [3, 4, 5, 7, 8])
def test_demo_plan_ceiling_bounds_for_any_n(n):
    rates = [30 - 3 * i for i in range(n)]
    plan = _demo_plan(n, rates, "bangalore")
    profile = get_city_profile("bangalore")

    assert plan["city_max"] == profile.signal_bounds.max_green
    assert plan["groups"], "expected at least one compatibility group"
    shares = [g["share"] for g in plan["groups"] if g["demand"] > 0]
    assert shares and sum(shares) == pytest.approx(1.0)
    for g in plan["groups"]:
        if g["demand"] <= 0:
            assert g["share"] == 0.0
            continue
        assert plan["min_green"] <= g["green"] <= plan["city_max"] + 1e-9
        assert g["green"] <= g["ceiling"] + 1e-9
        assert g["ceiling"] <= plan["city_max"] + 1e-9
        assert g["clamped"] == (g["raw_green"] > g["ceiling"] + 1e-9)


def test_demo_plan_low_share_group_is_ceiling_clamped():
    # One dominant approach: the small east/west group must hit its ceiling.
    plan = _demo_plan(4, [50, 50, 5, 5], "mumbai")
    small = [g for g in plan["groups"] if g["label"] == "East + West"]
    assert small and small[0]["clamped"]
    assert small[0]["green"] == pytest.approx(small[0]["ceiling"])


def test_demo_plan_rejects_bad_n_and_rates():
    with pytest.raises(ValueError):
        _approach_names(2)
    with pytest.raises(ValueError):
        _demo_plan(4, [10, 10], "mumbai")
