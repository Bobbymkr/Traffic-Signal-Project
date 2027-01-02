"""Independent-sensor agreement before a camera plan reaches a controller.

Loops/radar are the authority for *whether* an approach has demand; the camera
supplies the class mix and queue detail. Presence must agree on every approach
before a write is allowed. Faulty or silent detectors fail closed — the safe
action is to hold the approved plan, not to trust a blind camera.

Stdlib only; duck-typed statuses and estimates so no adapter is imported here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

DIRECTIONS = ("north", "south", "east", "west")
DEFAULT_DETECTOR_MAPPING = {"1": "north", "2": "south", "3": "east", "4": "west"}


@dataclass(frozen=True)
class Agreement:
    allowed: bool
    reason: str
    loop_present: Mapping[str, bool]


def detector_presence(
    statuses: Optional[Iterable[Any]],
    detector_mapping: Optional[Mapping[str, str]] = None,
    occupancy_threshold_pct: float = 5.0,
) -> tuple[dict[str, bool], list[str]]:
    """Map SNMP detector IDs to approach presence; report faulty detector IDs."""
    mapping = detector_mapping or DEFAULT_DETECTOR_MAPPING
    present = {d: False for d in dict.fromkeys([*DIRECTIONS, *mapping.values()])}
    faulty: list[str] = []
    for det in statuses or []:
        det_id = str(getattr(det, "detector_id", ""))
        if getattr(det, "fault", False):
            faulty.append(det_id)
            continue
        direction = mapping.get(det_id)
        if direction is None or direction not in present:
            continue
        present[direction] = bool(
            getattr(det, "occupied", False)
            or getattr(det, "volume", 0) > 0
            or getattr(det, "occupancy_pct", 0.0) >= occupancy_threshold_pct
        )
    return present, faulty


def check_agreement(
    estimate: Any,
    statuses: Optional[Iterable[Any]],
    detector_mapping: Optional[Mapping[str, str]] = None,
    occupancy_threshold_pct: float = 5.0,
) -> Agreement:
    """Allow a write only when camera and loop presence match on every approach."""
    statuses = list(statuses or [])
    if not statuses:
        return Agreement(False, "no_independent_data", {})

    present, faulty = detector_presence(statuses, detector_mapping, occupancy_threshold_pct)
    if faulty:
        return Agreement(False, f"detector_fault:{','.join(faulty)}", present)

    by_direction = getattr(estimate, "by_direction", {}) or {}
    all_directions = set(present) | set(by_direction)
    camera_present = {
        d: bool(getattr(by_direction.get(d), "vehicle_count", 0) > 0) for d in all_directions
    }
    loop_view = {d: present.get(d, False) for d in all_directions}
    mismatch = sorted(d for d in all_directions if camera_present[d] != loop_view[d])
    if mismatch:
        return Agreement(False, f"sensor_disagreement:{','.join(mismatch)}", present)
    if not any(loop_view.values()):
        return Agreement(False, "no_demand", present)
    return Agreement(True, "agree", present)
