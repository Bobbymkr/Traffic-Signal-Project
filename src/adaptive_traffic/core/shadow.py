"""Shadow-run verdict: can a junction be promoted from shadow to authority?

Pure aggregation over per-frame outcomes. No controller writes, no model
training, no I/O — the CLI collects rows, this module applies the gate.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional, Sequence


def _green(greens: Mapping[Any, float], idx: int) -> Optional[float]:
    value = greens.get(idx, greens.get(str(idx)))
    return None if value is None else float(value)


def summarize(
    rows: Sequence[Mapping[str, Any]],
    gt: Optional[Sequence[int]] = None,
    min_green_s: float = 7.0,
    rmse_limit: float = 0.5,
) -> dict[str, Any]:
    """Gate on non-blind detection, hand-count RMSE, and no starved approach."""
    n = len(rows)
    det_total = sum(int(r.get("detected", 0)) for r in rows)
    blind = n == 0 or det_total == 0

    rmse: Optional[float] = None
    if gt is not None and len(gt) == n and n:
        err = [int(r.get("queued", 0)) - int(g) for r, g in zip(rows, gt)]
        rmse = round(math.sqrt(sum(e * e for e in err) / n), 3)

    starvation = 0
    for row in rows:
        demands = row.get("demands", []) or []
        greens = row.get("greens", {}) or {}
        for idx, demand in enumerate(demands):
            green = _green(greens, idx)
            if demand and green is not None and green < min_green_s:
                starvation += 1

    would_have_held = sum(
        1 for r in rows if r.get("would_hold_reason", "none") not in ("none", "")
    )

    reasons: list[str] = []
    if blind:
        reasons.append("detector_blind")
    if gt is None:
        reasons.append("hand_counts_required")
    elif rmse is not None and rmse > rmse_limit:
        reasons.append(f"queue_rmse={rmse}>{rmse_limit}")
    if starvation:
        reasons.append(f"starvation_violations={starvation}")

    verdict = "INCONCLUSIVE" if blind else ("HOLD" if reasons else "DEPLOY_CANDIDATE")
    return {
        "frames": n,
        "det_total": det_total,
        "blind": blind,
        "queue_rmse": rmse,
        "starvation_violations": starvation,
        "would_have_held": would_have_held,
        "verdict": verdict,
        "reasons": reasons,
    }
