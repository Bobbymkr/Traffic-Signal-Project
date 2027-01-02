"""Estimate -> decide -> actuate bridge (Phase C lab slice).

The missing link the pipeline docstring called out: ``StagedPipeline`` ends at
an estimate, and the engine decides from sim-internal lane vehicles. This
module binds them — estimator output becomes lane demand, the engine picks a
phase, and the phase plan goes out as an NTCIP cycle config:

  frame -> StagedPipeline.process -> inject_estimate -> decide -> actuate

``run_frame`` is the one-call closed loop shared by the CI-sim script
(``scripts/run_closed_loop.py``) and the integration test. The future edge
runner calls the same function per drained frame.
"""

import itertools
import logging
import time
from typing import Any, Optional

from adaptive_traffic.core.control.policies import (
    EmergencyEvent,
    ManualRegistry,
    resolve_priority,
)
from adaptive_traffic.core.monitoring import observe_actuation
from adaptive_traffic.core.ports.ntcip_port import (
    NTCIPCycleConfig,
    NTCIPPhaseTiming,
)
from adaptive_traffic.core.safety import ActuationGate, SafetyEnvelope, same_plan
from adaptive_traffic.core.sensing import check_agreement

logger = logging.getLogger(__name__)

YELLOW_S = 5.0
ALL_RED_S = 2.0

_vid = itertools.count()


def _as_direction(name: str):
    from adaptive_traffic.core.simulation.engine import Direction

    try:
        return Direction[name.upper()]
    except KeyError:
        logger.warning(f"closed_loop: unknown direction {name!r}, skipping")
        return None


def inject_estimate(sim, intersection_id: str, estimate) -> dict[str, int]:
    """Replace the sim's demand set with estimator output.

    Removes previously injected queued vehicles (speed < 1, position < 50 —
    exactly the ``_group_demand`` predicate) and adds one stopped vehicle per
    counted vehicle, spread round-robin over the direction's lanes. Vehicle
    types follow the estimate's per-class breakdown when present (so the
    weighted green policy sees the true mix); otherwise all-CAR (legacy).
    Returns per-direction injected counts. Unknown direction names are skipped.
    """
    from adaptive_traffic.core.domain import VehicleType
    from adaptive_traffic.core.simulation.engine import Vehicle

    # Estimator class key -> sim VehicleType (schema has no tractor/bus_pedigree
    # members; they discharge like their closest heavy class).
    _CLASS_VTYPE = {
        "car": VehicleType.CAR,
        "bus": VehicleType.BUS,
        "truck": VehicleType.TRUCK,
        "two_wheeler": VehicleType.MOTORCYCLE,
        "cycle": VehicleType.BICYCLE,
        "autorickshaw": VehicleType.AUTO,
        "tractor": VehicleType.TRUCK,
        "bus_pedigree": VehicleType.BUS,
    }

    ix = sim.intersections[intersection_id]
    for lane in ix.lanes.values():
        lane.vehicles = [v for v in lane.vehicles if not (v.speed < 1.0 and v.position < 50)]

    injected: dict[str, int] = {}
    lanes_by_dir: dict[str, list] = {}
    for lane in ix.lanes.values():
        lanes_by_dir.setdefault(lane.direction.value, []).append(lane)

    by_class = getattr(estimate, "by_class", None) or {}
    for name, queue in (estimate.by_direction or {}).items():
        direction = _as_direction(name)
        if direction is None:
            continue
        lanes = lanes_by_dir.get(direction.value)
        if not lanes:
            logger.warning(f"closed_loop: no lanes for direction {name!r}, queue dropped")
            continue
        class_counts = by_class.get(name)
        if class_counts:
            typed: list = []
            for cls, n in class_counts.items():
                typed.extend([_CLASS_VTYPE.get(cls, VehicleType.CAR)] * int(n))
            # Pad/truncate to the direction total (defensive: class sums from
            # older estimates may disagree by rounding).
            while len(typed) < queue.vehicle_count:
                typed.append(VehicleType.CAR)
            typed = typed[: queue.vehicle_count]
        else:
            typed = [VehicleType.CAR] * queue.vehicle_count
        n_lanes = len(lanes)
        for k, vtype in enumerate(typed):
            slot = k % n_lanes
            lane = lanes[slot]
            lane_count = (len(typed) - slot + n_lanes - 1) // n_lanes
            spacing = min(7.0, 44.0 / max(1, lane_count))
            lane.vehicles.append(
                Vehicle(
                    id=next(_vid),
                    vehicle_type=vtype,
                    direction=direction,
                    lane=lane.lane_index,
                    position=5.0 + (k // n_lanes) * spacing,
                    speed=0.0,
                    target_speed=0.0,
                )
            )
        injected[direction.value] = injected.get(direction.value, 0) + queue.vehicle_count
    return injected


def decide(
    sim,
    intersection_id: str,
    manual: Optional[ManualRegistry] = None,
    emergency: Optional[EmergencyEvent] = None,
) -> dict[str, Any]:
    """Refresh the green plan from current lane demand and pick next phase.

    Priority (operator rule): an ACTIVE manual protocol on this route owns the
    signal — EVP preempts there are suppressed; elsewhere EVP forces its
    group green; otherwise the adaptive plan runs. ``mode`` reports which fired.
    """
    ix = sim.intersections[intersection_id]
    n_groups = len(ix.compatibility_groups)
    verdict = resolve_priority(intersection_id, None, manual, emergency)
    if verdict == "manual":
        mode = "manual"
        demands = sim._refresh_green_plan(ix)
        phase = ix.current_phase  # human owns the signal: hold, don't rotate
    elif verdict == "evp" and emergency is not None:
        mode = "evp"
        demands = sim._refresh_green_plan(ix)
        target = emergency.group_idx
        cur_group_str, stage = ix.current_phase.split("_", 1)
        cur_group = int(cur_group_str)
        pending = getattr(sim, "_pending_evp", None)
        # Never jump green-to-green across conflicting groups: clear through
        # yellow and (when > 0) all-red first.
        if ix.current_phase == f"{target}_green" or not (0 <= target < n_groups):
            phase = ix.current_phase
            if pending is not None:
                pending.pop(ix.id, None)
        elif stage == "green":
            if pending is not None:
                pending[ix.id] = target
            phase = f"{cur_group}_yellow"
        elif stage == "yellow":
            all_red_phase = f"{cur_group}_all_red"
            if (
                all_red_phase in ix.phase_sequence
                and float(ix.signal_timing.get(all_red_phase, 0.0)) > 0.0
            ):
                if pending is not None:
                    pending[ix.id] = target
                phase = all_red_phase
            else:
                if pending is not None:
                    pending.pop(ix.id, None)
                phase = f"{target}_green"
        else:
            if pending is not None:
                pending.pop(ix.id, None)
            phase = f"{target}_green"
        ix.current_phase = phase
        ix.phase_timer = 0.0
        sim._update_lane_signals(ix)
    else:
        mode = "adaptive"
        demands, phase = sim.decide(ix)
        ix.current_phase = phase
        ix.phase_timer = 0.0
        sim._update_lane_signals(ix)
    greens = {i: float(ix.signal_timing.get(f"{i}_green", 30)) for i in range(n_groups)}
    ceilings = getattr(sim, "_ceiling_cache", {}).get(intersection_id, {})
    shares = getattr(sim, "_share_cache", {}).get(intersection_id, {})
    raws = getattr(sim, "_raw_green_cache", {}).get(intersection_id, {})
    return {
        "phase": phase,
        "demands": demands,
        "mode": mode,
        "greens": greens,
        # Per-group demand-share ceiling inputs/outputs (empty groups report
        # the city max ceiling and 0 share; fallback = the served green when
        # adaptive scheduling did not refresh a plan).
        "ceilings": {i: float(ceilings.get(i, greens[i])) for i in range(n_groups)},
        "shares": {i: float(shares.get(i, 0.0)) for i in range(n_groups)},
        "raw_greens": {i: float(raws.get(i, greens[i])) for i in range(n_groups)},
    }


def _resolve_clearance(
    sim, yellow_s: Optional[float], all_red_s: Optional[float]
) -> tuple[float, float]:
    bounds = getattr(getattr(sim, "city_profile", None), "signal_bounds", None)
    y = float(
        yellow_s if yellow_s is not None else (bounds.yellow if bounds is not None else YELLOW_S)
    )
    ar = float(
        all_red_s
        if all_red_s is not None
        else (bounds.all_red if bounds is not None else ALL_RED_S)
    )
    return y, ar


def build_cycle_config(
    sim,
    intersection_id: str,
    yellow_s: Optional[float] = None,
    all_red_s: Optional[float] = None,
) -> NTCIPCycleConfig:
    """Group-green plan -> NTCIP cycle. Same math for live and shadow runs."""
    ix = sim.intersections[intersection_id]
    n = len(ix.compatibility_groups)
    y_default, ar_default = _resolve_clearance(sim, yellow_s, all_red_s)
    greens = [float(ix.signal_timing.get(f"{i}_green", 30)) for i in range(n)]
    yellows = [
        float(yellow_s if yellow_s is not None else ix.signal_timing.get(f"{i}_yellow", y_default))
        for i in range(n)
    ]
    all_reds = [
        float(
            all_red_s if all_red_s is not None else ix.signal_timing.get(f"{i}_all_red", ar_default)
        )
        for i in range(n)
    ]
    cycle = sum(g + y + ar for g, y, ar in zip(greens, yellows, all_reds))
    return NTCIPCycleConfig(
        cycle_length=cycle,
        offset=float(getattr(ix, "offset_s", 0.0)),
        phases=[
            NTCIPPhaseTiming(
                phase_number=i + 1,
                green_time=g,
                yellow_time=y,
                red_time=cycle - g - y - ar,
            )
            for i, (g, y, ar) in enumerate(zip(greens, yellows, all_reds))
        ],
    )


def _config_dict(cfg: NTCIPCycleConfig | None) -> dict[str, Any] | None:
    if cfg is None:
        return None
    return {
        "cycle_length": cfg.cycle_length,
        "offset": cfg.offset,
        "greens": {p.phase_number: p.green_time for p in cfg.phases},
    }


def _revert_to_approved(stmp, gate: ActuationGate) -> None:
    """Instant hand-back: put the controller on its pre-adaptive plan."""
    if gate.approved is not None:
        stmp.set_phase_timing(gate.approved)


def actuate(
    stmp,
    sim,
    intersection_id: str,
    yellow_s: Optional[float] = None,
    all_red_s: Optional[float] = None,
    gate: ActuationGate | None = None,
    deny_reason: str | None = None,
) -> tuple[bool, NTCIPCycleConfig]:
    """Translate the engine's group-green plan into an NTCIP cycle + SET it.

    Phase number = group index + 1; red fills the remainder of the cycle —
    the same math as ``PUT /signals/{id}/timing`` in the API layer. A gate,
    when supplied, makes the write advisory: envelope-checked, change-only,
    and confirmed by read-back with a revert to the approved plan on mismatch.
    """
    cfg = build_cycle_config(sim, intersection_id, yellow_s, all_red_s)

    if gate is not None and deny_reason:
        gate.reason = deny_reason
        return False, cfg
    if gate is not None:
        gate.approve(stmp.get_phase_timing())
        if not gate.allow(cfg):
            return False, cfg

    ok = bool(stmp.set_phase_timing(cfg))
    if gate is not None:
        if not ok:
            gate.reason = "set_failed"
        elif not same_plan(stmp.get_phase_timing(), cfg, gate.envelope.tolerance_s):
            # Read-back disagrees: the controller is authority, put its plan back.
            if gate.approved is not None:
                stmp.set_phase_timing(gate.approved)
            gate.reason = "readback_mismatch_reverted"
            return False, cfg
        else:
            gate.mark_sent(cfg)
    return ok, cfg


def run_frame(
    pipe,
    sim,
    intersection_id: str,
    stmp,
    frame: Any,
    manual: Optional[ManualRegistry] = None,
    emergency: Optional[EmergencyEvent] = None,
    shadow: bool = False,
) -> dict[str, Any]:
    """One closed-loop iteration: detect -> estimate -> decide -> actuate.

    Writes are advisory: a per-sim gate holds the plan when the camera is
    blind or the plan is unchanged, and reverts on controller read-back
    mismatch. ``actuation`` separates a held write from a controller failure.
    """
    stages = pipe.process(frame)
    raw = stages.detections
    dets = raw.detections if hasattr(raw, "detections") else raw
    injected = inject_estimate(sim, intersection_id, stages.estimate)
    t_decide = time.perf_counter()
    plan = decide(sim, intersection_id, manual=manual, emergency=emergency)
    decide_ms = (time.perf_counter() - t_decide) * 1000
    gate = getattr(sim, "actuation_gate", None)
    if gate is None:
        ix_now = sim.intersections[intersection_id]
        gate = ActuationGate(
            SafetyEnvelope.from_profile(
                getattr(sim, "city_profile", None),
                n_groups=len(ix_now.compatibility_groups),
            )
        )
        sim.actuation_gate = gate

    # Field mode: loops/radar decide presence, camera supplies the class mix.
    detector = getattr(sim, "detector", None)
    if detector is None:
        sensing = "not_configured"
        deny = "no_detections" if not dets else None
    else:
        verdict = check_agreement(
            stages.estimate,
            detector.get_detector_status(),
            getattr(sim, "detector_mapping", None),
        )
        sensing = verdict.reason
        deny = verdict.reason if not verdict.allowed else ("no_detections" if not dets else None)

    authority = getattr(sim, "authority", None)
    authority_state = "not_configured"
    if authority is not None:
        allowed, authority_state = authority.authorize(intersection_id)
        if not allowed and deny is None:
            deny = authority_state

    total_dets = getattr(stages.estimate, "detections_total", 0)
    matched_dets = getattr(stages.estimate, "detections_matched", total_dets)
    roi_miss = round((total_dets - matched_dets) / total_dets, 3) if total_dets else 0.0

    result: dict[str, Any] = {
        "detected": len(dets),
        "queued": stages.estimate.total_vehicles,
        "injected": injected,
        "phase": plan["phase"],
        "demands": plan["demands"],
        "mode": plan["mode"],
        "greens": plan["greens"],
        "ceilings": plan["ceilings"],
        "shares": plan["shares"],
        "raw_greens": plan["raw_greens"],
        "sensing": sensing,
        "authority": authority_state,
        "roi_miss_ratio": roi_miss,
        "stage_ms": {**stages.stage_ms, "decide": round(decide_ms, 3)},
    }

    if shadow:
        recommended = build_cycle_config(sim, intersection_id)
        actual = stmp.get_phase_timing() if stmp is not None else None
        result.update(
            cycle_length=recommended.cycle_length,
            actuated=False,
            actuation="shadow",
            gate_reason="shadow",
            would_hold_reason=deny or "none",
            recommended=_config_dict(recommended),
            actual=_config_dict(actual),
        )
        observe_actuation("shadow", "shadow")
        return result

    ok, cfg = actuate(stmp, sim, intersection_id, gate=gate, deny_reason=deny)
    held = gate.reason not in ("set_failed", "readback_mismatch_reverted")
    result.update(
        cycle_length=cfg.cycle_length,
        actuated=ok,
        actuation="sent" if ok else ("held" if held else "failed"),
        gate_reason=gate.reason,
    )

    if authority is not None:
        if ok:
            authority.record_write(intersection_id)
        else:
            # A controller or independent-sensor fault kills the lease at once.
            fault = None
            if gate.reason in ("set_failed", "readback_mismatch_reverted"):
                fault = gate.reason
            elif deny and (
                deny.startswith("detector_fault")
                or deny.startswith("sensor_disagreement")
                or deny == "no_independent_data"
            ):
                fault = deny
            if fault:
                authority.revoke(intersection_id, fault)
                if gate.reason != "readback_mismatch_reverted":
                    _revert_to_approved(stmp, gate)
    observe_actuation(result["actuation"], result["gate_reason"])
    return result


def create_loop(
    sim_config: Optional[dict] = None,
    intersection_config: Optional[dict] = None,
    city_profile=None,
    detector: Any = None,
    authority: Any = None,
):
    """Fresh (sim, intersection_id) pair for loops: default 4-way, adaptive."""
    from adaptive_traffic.core.simulation.engine import create_intersection, create_simulation

    sim = create_simulation({"adaptive_scheduling": True, **(sim_config or {})}, city_profile)
    ix = create_intersection({"id": "loop-1", **(intersection_config or {})}, city_profile)
    sim.add_intersection(ix)
    sim.actuation_gate = ActuationGate(
        SafetyEnvelope.from_profile(city_profile, n_groups=len(ix.compatibility_groups))
    )
    if detector is not None:
        sim.detector = detector
        sim.detector_mapping = getattr(
            getattr(city_profile, "ntcip_config", None), "detector_mapping", None
        )
    if authority is not None:
        sim.authority = authority
    return sim, ix.id
