"""Fail-safe actuation gate: envelope, change-only writes, read-back revert."""

from adaptive_traffic.core.closed_loop import actuate
from adaptive_traffic.core.ports.ntcip_port import NTCIPCycleConfig, NTCIPPhaseTiming
from adaptive_traffic.core.safety import (
    ActuationGate,
    SafetyEnvelope,
    same_plan,
    within_envelope,
)


def _cfg(green_1: float, green_2: float = 30.0) -> NTCIPCycleConfig:
    cycle = green_1 + green_2 + 14.0
    return NTCIPCycleConfig(
        cycle_length=cycle,
        offset=0.0,
        phases=[
            NTCIPPhaseTiming(1, green_1, 5.0, cycle - green_1 - 5.0 - 2.0),
            NTCIPPhaseTiming(2, green_2, 5.0, cycle - green_2 - 5.0 - 2.0),
        ],
    )


class _Ix:
    compatibility_groups = [[0], [1]]

    def __init__(self, green_1: float):
        self.signal_timing = {"0_green": green_1, "1_green": 30.0}


class _Sim:
    def __init__(self, green_1: float):
        self.intersections = {"main": _Ix(green_1)}


class _FakeStmp:
    def __init__(self, readbacks):
        self._readbacks = list(readbacks)
        self.calls = []

    def get_phase_timing(self):
        return self._readbacks.pop(0)

    def set_phase_timing(self, cfg):
        self.calls.append(cfg)
        return True


def test_envelope_rejects_oversize_green():
    env = SafetyEnvelope(min_green_s=7.0, max_green_s=90.0, max_cycle_s=400.0)
    assert within_envelope(_cfg(20.0), env)
    assert not within_envelope(_cfg(91.0), env)


def test_gate_writes_only_on_change():
    gate = ActuationGate()
    gate.approve(_cfg(30.0))

    cfg = _cfg(20.0)
    assert gate.allow(cfg) is True
    gate.mark_sent(cfg)

    assert gate.allow(_cfg(20.0)) is False
    assert gate.reason == "unchanged"
    assert gate.allow(_cfg(25.0)) is True
    assert same_plan(_cfg(20.0), _cfg(20.5), tolerance_s=1.0)


def test_gate_fails_closed_without_approved_plan():
    gate = ActuationGate()
    assert gate.allow(_cfg(20.0)) is False
    assert gate.reason == "no_approved_plan"


def test_envelope_violation_never_reaches_controller():
    gate = ActuationGate()
    gate.approve(_cfg(30.0))
    stmp = _FakeStmp([_cfg(30.0)])

    ok, _ = actuate(stmp, _Sim(100.0), "main", gate=gate)

    assert ok is False
    assert gate.reason == "outside_envelope"
    assert stmp.calls == []


def test_readback_mismatch_reverts_approved_plan():
    approved = _cfg(30.0)
    gate = ActuationGate()
    stmp = _FakeStmp([approved, _cfg(55.0)])

    ok, proposed = actuate(stmp, _Sim(20.0), "main", gate=gate)

    assert ok is False
    assert gate.reason == "readback_mismatch_reverted"
    assert stmp.calls[0] is proposed
    assert same_plan(stmp.calls[1], approved)
