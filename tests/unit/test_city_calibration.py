"""Regression tests for Phase C-cal city calibration & wiring fixes."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals"))

from runner import run_scenario

from adaptive_traffic.config.city_profiles import get_city_profile
from adaptive_traffic.core.analytics.queue_estimator import LaneQueue, QueueEstimate
from adaptive_traffic.core.closed_loop import (
    build_cycle_config,
    create_loop,
    decide,
    inject_estimate,
)
from adaptive_traffic.core.domain import Direction, VehicleType
from adaptive_traffic.core.simulation.behavior import DISCIPLINE_PRESETS, BehaviorEngine
from adaptive_traffic.core.simulation.engine import (
    Vehicle,
    create_intersection,
    create_simulation,
)


@pytest.mark.parametrize("city", ["mumbai", "delhi", "bangalore", "tier2_default"])
def test_city_profile_simulation_steps_cleanly(city):
    profile = get_city_profile(city)
    sim = create_simulation({"seed": 7, "total_generation_rate": 3600}, city_profile=profile)
    sim.add_intersection(create_intersection({}, city_profile=profile))
    for _ in range(50):
        sim.step()
    assert sim._speed_compliance[VehicleType.CAR] == pytest.approx(
        DISCIPLINE_PRESETS[profile.behavior_preset].speed_compliance_factor
    )


def test_behavior_engine_preserves_preset_rates():
    disc = BehaviorEngine("disciplined")._profile(VehicleType.CAR)
    urb = BehaviorEngine("typical_urban")._profile(VehicleType.CAR)
    agg = BehaviorEngine("aggressive_metro")._profile(VehicleType.CAR)

    assert disc.red_light_violation_prob == pytest.approx(
        DISCIPLINE_PRESETS["disciplined"].red_light_violation_prob
    )
    assert urb.red_light_violation_prob == pytest.approx(
        DISCIPLINE_PRESETS["typical_urban"].red_light_violation_prob
    )
    assert agg.red_light_violation_prob == pytest.approx(
        DISCIPLINE_PRESETS["aggressive_metro"].red_light_violation_prob
    )
    assert disc.lane_drift_prob < urb.lane_drift_prob < agg.lane_drift_prob
    assert (
        disc.stop_line_encroachment_mean_m
        < urb.stop_line_encroachment_mean_m
        < agg.stop_line_encroachment_mean_m
    )


def test_city_profile_vehicle_mix_and_bounds_propagated():
    mumbai = get_city_profile("mumbai")
    sim = create_simulation({}, city_profile=mumbai)
    ix = create_intersection({}, city_profile=mumbai)
    sim.add_intersection(ix)

    weights = sim._vehicle_mix_weights()
    assert weights[3] == pytest.approx(mumbai.vehicle_mix.two_wheeler)
    assert ix.signal_timing["0_all_red"] == pytest.approx(mumbai.signal_bounds.all_red)
    assert ix.signal_timing["0_yellow"] == pytest.approx(mumbai.signal_bounds.yellow)

    cfg = build_cycle_config(sim, ix.id)
    expected_cycle = (30 + 5 + 3) * 2
    assert cfg.cycle_length == pytest.approx(expected_cycle)


def test_waterlogged_usable_lane_fraction_caps_lane_drift():
    profile = get_city_profile("mumbai")  # 4 lanes/approach
    sim = create_simulation({"weather_state": "waterlogged"}, city_profile=profile)
    ix = create_intersection({}, city_profile=profile)
    sim.add_intersection(ix)

    assert sim._usable_lane_count(ix, Direction.NORTH) == 2
    veh = Vehicle(
        id=1,
        vehicle_type=VehicleType.CAR,
        direction=Direction.NORTH,
        lane=1,
        position=40.0,
        speed=5.0,
        target_speed=10.0,
    )
    ix.lanes["north_1"].vehicles.append(veh)
    # Adjacent lane 2 is above usable=2; drift must either avoid >=2 or target lane 0
    sim.rng = random.Random(0)
    if sim._try_lane_drift(veh, ix.lanes["north_1"], ix):
        assert veh.lane < 2


def test_inject_estimate_keeps_large_queue_within_50m_zone():
    profile = get_city_profile("tier2_default")
    sim, ix_id = create_loop(
        city_profile=profile,
        intersection_config={"lanes_per_direction": 2},
    )
    est = QueueEstimate(
        intersection_id=ix_id,
        timestamp=0.0,
        lanes=[],
        by_direction={"north": LaneQueue("north_0", "north", 50, 250.0, 5.0, 1.0)},
        total_vehicles=50,
        total_length_m=250.0,
    )
    inject_estimate(sim, ix_id, est)
    plan = decide(sim, ix_id)
    assert sum(plan["demands"]) == 50


def test_eval_runner_threads_city_profile():
    res = run_scenario(
        {
            "name": "city_smoke",
            "city_profile": "mumbai",
            "geometry": {"approaches": ["north", "south", "east", "west"]},
            "steps": 150,
        }
    )
    assert "adaptive" in res and "fixed" in res
    assert res["adaptive"]["dec_p95_ms"] < 10.0


def test_city_profile_modules_resolve_canonical_json_registry():
    from adaptive_traffic.config import city_profile, city_profiles

    assert city_profile.list_city_profiles() == city_profiles.list_city_profiles()
    assert city_profile.get_city_profile("mumbai") == city_profiles.get_city_profile("mumbai")
    assert city_profiles.get_registry().profiles_dir.parts[-2:] == ("configs", "city_profiles")
