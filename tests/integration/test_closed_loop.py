"""Closed-loop integration: frame -> detect -> estimate -> decide -> actuate.

First test in the repo to exercise the whole path in one go (Phase C lab
slice). Detector is faked (fast, deterministic); estimator, engine scheduler,
cycle math, and STMP actuation are all real. One variant uses the real int8
model on noise frames to prove the true E2E including model load.
"""

import numpy as np
import pytest

from adaptive_traffic.adapters.ntcip_stmp import MockNTCIP1202STMPAdapter
from adaptive_traffic.config.city_profile import get_city_profile
from adaptive_traffic.core.analytics.queue_estimator import LaneQueue, QueueEstimate, QueueEstimator
from adaptive_traffic.core.authority import AuthorityLease, AuthorityRegistry
from adaptive_traffic.core.closed_loop import build_cycle_config, create_loop, decide, run_frame
from adaptive_traffic.core.domain import VehicleDetection
from adaptive_traffic.core.pipeline import StagedPipeline
from adaptive_traffic.core.ports.ntcip_port import NTCIPDetectorStatus


def _car(x1, y1=300, y2=460):
    cx = (x1 + x1 + 50) // 2
    return VehicleDetection(
        class_id=0,
        class_name="car",
        confidence=0.9,
        bbox=(x1, y1, x1 + 50, y2),
        center=(cx, (y1 + y2) // 2),
    )


class FakeDetector:
    def __init__(self, dets):
        self.dets = dets

    def detect(self, frame):
        return self.dets


@pytest.fixture()
def loop():
    profile = get_city_profile("bangalore")
    sim, ix_id = create_loop(city_profile=profile)
    stmp = MockNTCIP1202STMPAdapter({})
    return profile, sim, ix_id, stmp


def test_full_loop_canned_detections(loop):
    profile, sim, ix_id, stmp = loop
    # bottom-half bboxes -> south approach, inside the 50m queue zone
    pipe = StagedPipeline(FakeDetector([_car(50), _car(300), _car(500)]), QueueEstimator(profile))
    r = run_frame(pipe, sim, ix_id, stmp, object())

    assert r["detected"] == 3 and r["queued"] == 3
    assert r["roi_miss_ratio"] == 0.0
    assert r["injected"] == {"south": 3} and sum(r["demands"]) == 3
    assert r["actuated"] is True
    assert set(r["stage_ms"]) >= {"detect", "estimate"}
    # demand green: 3*2.0+2 = 8s -> efficiency floor 15s; empty group -> base 30s
    assert r["greens"] == {0: 15.0, 1: 30.0}
    assert r["cycle_length"] == pytest.approx(15 + 30 + 2 * 5 + 2 * 2)
    pushed = stmp.get_phase_timing()
    assert pushed.cycle_length == pytest.approx(r["cycle_length"])
    assert [p.green_time for p in pushed.phases] == [15.0, 30.0]


def test_demand_steers_next_phase(loop):
    _, sim, ix_id, _ = loop
    est = QueueEstimate(
        intersection_id=ix_id,
        timestamp=0.0,
        lanes=[],
        by_direction={"east": LaneQueue("east_0", "east", 6, 30.0, 5.0, 0.9)},
        total_vehicles=6,
        total_length_m=30.0,
    )
    from adaptive_traffic.core.closed_loop import inject_estimate

    inject_estimate(sim, ix_id, est)
    first = decide(sim, ix_id)  # 0_green -> 0_yellow (yellow always follows green)
    assert first["phase"] == "0_yellow"
    second = decide(sim, ix_id)  # 0_yellow -> 0_all_red (clearance before switch)
    assert second["phase"] == "0_all_red"
    third = decide(sim, ix_id)  # east-only demand -> E/W group served next
    assert third["phase"] == "1_green"
    assert third["demands"][1] == 6


def test_evp_clears_via_yellow_and_all_red_before_switching(loop):
    _, sim, ix_id, _ = loop
    from adaptive_traffic.core.control.policies import EmergencyEvent

    evp = EmergencyEvent(intersection_id=ix_id, group_idx=1)
    # From 0_green, EVP must step 0_yellow -> 0_all_red -> 1_green (never 0_green -> 1_green)
    step1 = decide(sim, ix_id, emergency=evp)
    assert step1["mode"] == "evp" and step1["phase"] == "0_yellow"
    step2 = decide(sim, ix_id, emergency=evp)
    assert step2["mode"] == "evp" and step2["phase"] == "0_all_red"
    step3 = decide(sim, ix_id, emergency=evp)
    assert step3["mode"] == "evp" and step3["phase"] == "1_green"
    # Once on 1_green, continued EVP holds 1_green
    step4 = decide(sim, ix_id, emergency=evp)
    assert step4["phase"] == "1_green"


def test_sim_executes_all_red_clearance_with_all_lanes_red():
    profile = get_city_profile("mumbai")  # yellow=5, all_red=3
    from adaptive_traffic.core.simulation.engine import create_intersection, create_simulation

    sim = create_simulation({"seed": 1, "adaptive_scheduling": False}, city_profile=profile)
    ix = create_intersection({"id": "clr-1", "green_time": 10}, city_profile=profile)
    sim.add_intersection(ix)

    seen_all_red = False
    prev_phase = ix.current_phase
    for _ in range(300):  # 30s > 10s green + 5s yellow + 3s all_red
        sim.step()
        cur_phase = ix.current_phase
        if cur_phase != prev_phase:
            if cur_phase.endswith("_green") and prev_phase.endswith("_green"):
                pytest.fail(f"direct green-to-green switch: {prev_phase} -> {cur_phase}")
            prev_phase = cur_phase
        if cur_phase.endswith("_all_red"):
            seen_all_red = True
            assert all(lane.signal_state == "red" for lane in ix.lanes.values())
            assert sim.get_intersection_state("clr-1")["active_approaches"] == []
    assert seen_all_red is True


def test_empty_frame_holds_the_approved_plan(loop):
    profile, sim, ix_id, stmp = loop
    pipe = StagedPipeline(FakeDetector([]), QueueEstimator(profile))
    r = run_frame(pipe, sim, ix_id, stmp, object())

    assert r["detected"] == 0 and r["queued"] == 0
    assert r["demands"] == [0, 0] and r["actuated"] is False
    assert r["actuation"] == "held" and r["gate_reason"] == "no_detections"
    assert r["phase"] in ("0_green", "0_yellow")  # nothing waiting: hold position
    assert stmp.get_phase_timing().cycle_length == 120  # approved plan untouched


class _Loops:
    def __init__(self, statuses):
        self.statuses = statuses

    def get_detector_status(self):
        return self.statuses


def test_loop_sensor_agreement_allows_write(loop):
    profile, sim, ix_id, stmp = loop
    # Camera sees south; south loop (detector 2) confirms presence.
    sim.detector = _Loops([NTCIPDetectorStatus("2", True, False, 2, 20.0)])
    sim.detector_mapping = profile.ntcip_config.detector_mapping
    pipe = StagedPipeline(FakeDetector([_car(50), _car(300)]), QueueEstimator(profile))

    r = run_frame(pipe, sim, ix_id, stmp, object())

    assert r["sensing"] == "agree"
    assert r["actuation"] == "sent"


def test_loop_sensor_disagreement_holds_write(loop):
    profile, sim, ix_id, stmp = loop
    # Camera sees south but the only live loop is north -> abstain.
    sim.detector = _Loops([NTCIPDetectorStatus("1", True, False, 5, 20.0)])
    sim.detector_mapping = profile.ntcip_config.detector_mapping
    pipe = StagedPipeline(FakeDetector([_car(50), _car(300)]), QueueEstimator(profile))

    r = run_frame(pipe, sim, ix_id, stmp, object())

    assert r["sensing"].startswith("sensor_disagreement")
    assert r["actuation"] == "held" and r["actuated"] is False
    assert stmp.get_phase_timing().cycle_length == 120  # approved plan untouched


def test_shadow_mode_logs_without_writing(loop):
    profile, sim, ix_id, stmp = loop
    pipe = StagedPipeline(FakeDetector([_car(50), _car(300)]), QueueEstimator(profile))

    r = run_frame(pipe, sim, ix_id, stmp, object(), shadow=True)

    assert r["actuation"] == "shadow" and r["actuated"] is False
    assert r["recommended"]["cycle_length"] == r["cycle_length"]
    assert r["actual"]["cycle_length"] == 120
    assert stmp.get_phase_timing().cycle_length == 120  # controller untouched


def _lease():
    return AuthorityLease(
        intersection_id="loop-1",
        operator="engineer",
        shadow_verdict="DEPLOY_CANDIDATE",
        max_writes=5,
        valid_hours=(0, 24),
    )


def test_leased_run_counts_writes(loop):
    profile, sim, ix_id, stmp = loop
    authority = AuthorityRegistry()
    assert authority.activate(_lease()) == "ok"
    sim.authority = authority
    pipe = StagedPipeline(FakeDetector([_car(50), _car(300)]), QueueEstimator(profile))

    r = run_frame(pipe, sim, ix_id, stmp, object())

    assert r["authority"] == "leased" and r["actuation"] == "sent"
    assert authority.leases[ix_id].writes_used == 1


def test_revoked_lease_holds_before_any_write(loop):
    profile, sim, ix_id, stmp = loop
    authority = AuthorityRegistry()
    authority.activate(_lease())
    authority.revoke(ix_id, "operator")
    sim.authority = authority
    pipe = StagedPipeline(FakeDetector([_car(50), _car(300)]), QueueEstimator(profile))

    r = run_frame(pipe, sim, ix_id, stmp, object())

    assert r["authority"] == "lease_revoked" and r["actuation"] == "held"
    assert authority.leases[ix_id].writes_used == 0
    assert stmp.get_phase_timing().cycle_length == 120


class _FailingStmp:
    def __init__(self, approved):
        self.approved = approved
        self.calls = []

    def get_phase_timing(self):
        return self.approved

    def set_phase_timing(self, cfg):
        self.calls.append(cfg)
        return False


def test_controller_fault_revokes_lease_and_reverts(loop):
    profile, sim, ix_id, _ = loop
    approved = MockNTCIP1202STMPAdapter({}).get_phase_timing()
    failing = _FailingStmp(approved)
    authority = AuthorityRegistry()
    authority.activate(_lease())
    sim.authority = authority
    pipe = StagedPipeline(FakeDetector([_car(50), _car(300)]), QueueEstimator(profile))

    first = run_frame(pipe, sim, ix_id, failing, object())
    assert first["actuation"] == "failed" and first["gate_reason"] == "set_failed"
    assert authority.leases[ix_id].active is False
    assert authority.audit[-1]["reason"] == "set_failed"
    assert failing.calls[-1] is approved  # instant hand-back

    before = len(failing.calls)
    second = run_frame(pipe, sim, ix_id, failing, object())
    assert second["actuation"] == "held" and second["authority"] == "lease_revoked"
    assert len(failing.calls) == before


def test_cycle_config_carries_corridor_offset(loop):
    _, sim, ix_id, _ = loop
    sim.intersections[ix_id].offset_s = 35.0

    assert build_cycle_config(sim, ix_id).offset == 35.0


def test_real_model_end_to_end(loop):
    pytest.importorskip("onnxruntime")
    from adaptive_traffic.core.detection.adapters_onnx import OnnxDetector

    profile, sim, ix_id, stmp = loop
    detector = OnnxDetector.from_registry("models/registry/india-yolov8n-final")
    pipe = StagedPipeline(detector, QueueEstimator(profile))
    rng = np.random.default_rng(42)
    for _ in range(2):
        r = run_frame(pipe, sim, ix_id, stmp, rng.integers(0, 255, (640, 640, 3), dtype=np.uint8))
        assert r["actuation"] != "failed"  # blind noise holds; it must not break the controller
        assert set(r["stage_ms"]) >= {"detect", "estimate"}
