"""Fail-safe actuation gate for a live signal controller.

A camera-derived plan stays advisory: a write happens only when the plan is
inside the approved envelope, actually changed, and the controller read-back
agrees. No detections means hold the approved plan, never write a blind guess.

Stdlib only; duck-typed NTCIP config so no adapter is imported here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from adaptive_traffic.core.ports.ntcip_port import NTCIPCycleConfig


@dataclass(frozen=True)
class SafetyEnvelope:
    """Operator-approved bounds. Defaults match the repo's historic timing."""

    min_green_s: float = 7.0
    max_green_s: float = 90.0
    max_cycle_s: float = 400.0
    tolerance_s: float = 1.0

    @classmethod
    def from_profile(cls, profile: Any = None, n_groups: int = 4) -> "SafetyEnvelope":
        bounds = getattr(profile, "signal_bounds", None)
        if bounds is None:
            return cls()
        hi = float(bounds.max_green)
        return cls(
            min_green_s=float(bounds.min_green),
            max_green_s=hi,
            # n_groups x (max green + yellow + all-red): never reject a valid plan.
            max_cycle_s=max(
                240.0, max(1, int(n_groups)) * (hi + float(bounds.yellow) + float(bounds.all_red))
            ),
        )


def same_plan(
    a: Optional[NTCIPCycleConfig], b: Optional[NTCIPCycleConfig], tolerance_s: float = 1.0
) -> bool:
    """Compare cycle + per-phase green/yellow; red is controller-derived."""
    if a is None or b is None:
        return False
    if abs(a.cycle_length - b.cycle_length) > tolerance_s:
        return False
    if abs(a.offset - b.offset) > tolerance_s:
        return False
    pa = {p.phase_number: p for p in a.phases}
    pb = {p.phase_number: p for p in b.phases}
    if set(pa) != set(pb):
        return False
    return all(
        abs(pa[k].green_time - pb[k].green_time) <= tolerance_s
        and abs(pa[k].yellow_time - pb[k].yellow_time) <= tolerance_s
        for k in pa
    )


def within_envelope(cfg: NTCIPCycleConfig, envelope: SafetyEnvelope) -> bool:
    """Reject any plan outside the approved green/cycle bounds."""
    epsilon = 1e-6  # float noise only; tolerance is for plan comparison, not limits
    if cfg.cycle_length > envelope.max_cycle_s + epsilon:
        return False
    return all(
        envelope.min_green_s - epsilon <= phase.green_time <= envelope.max_green_s + epsilon
        for phase in cfg.phases
    )


@dataclass
class ActuationGate:
    """One gate per controller/run. Fail closed until a baseline is read."""

    envelope: SafetyEnvelope = None  # type: ignore[assignment]
    approved: Optional[NTCIPCycleConfig] = None
    last_sent: Optional[NTCIPCycleConfig] = None
    reason: str = "not_checked"

    def __post_init__(self) -> None:
        if self.envelope is None:
            self.envelope = SafetyEnvelope()

    def approve(self, cfg: Optional[NTCIPCycleConfig]) -> None:
        """Latch the controller's existing plan once as the revert target."""
        if cfg is not None and self.approved is None:
            self.approved = cfg

    def allow(self, cfg: NTCIPCycleConfig) -> bool:
        if not within_envelope(cfg, self.envelope):
            self.reason = "outside_envelope"
            return False
        if self.approved is None:
            self.reason = "no_approved_plan"
            return False
        if same_plan(cfg, self.last_sent, self.envelope.tolerance_s):
            self.reason = "unchanged"
            return False
        self.reason = "ok"
        return True

    def mark_sent(self, cfg: NTCIPCycleConfig) -> None:
        self.last_sent = cfg
        self.reason = "ok"
