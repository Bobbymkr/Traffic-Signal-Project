"""HTML for the video-test screen. Pure stdlib, no Streamlit imports.

The cycle strip is the main object on the page: its segment widths are the
actual green/yellow/all-red seconds. A ghosted strip means the write was held.
"""

from __future__ import annotations

from html import escape
from typing import Any, Mapping

_TABULAR = "font-variant-numeric:tabular-nums;"


def _greens(greens: Mapping[Any, Any]) -> list[tuple[int, float]]:
    out: list[tuple[int, float]] = []
    for key, value in greens.items():
        try:
            out.append((int(key), float(value)))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def cycle_strip(
    greens: Mapping[Any, Any],
    cycle: float,
    yellow: float,
    all_red: float,
    phase: str = "",
    accepted: bool = True,
    approved: Mapping[Any, Any] | None = None,
    group_names: Mapping[Any, Any] | None = None,
) -> str:
    """One horizontal signal cycle. Widths are proportional to real seconds."""
    rows = _greens(greens)
    if not rows:
        return (
            "<div style='border:1px dashed #94a3b8;border-radius:8px;padding:1rem;"
            "color:#64748b;font-size:.9rem'>No plan yet. Run the video to see the cycle.</div>"
        )
    phase_idx = ""
    if "_" in phase:
        phase_idx = phase.split("_", 1)[0]

    parts = []
    for idx, green in rows:
        total = green + yellow + all_red
        active = phase_idx == str(idx)
        ring = "box-shadow:inset 0 -4px 0 #2563eb;" if active else ""
        name = str((group_names or {}).get(idx, (group_names or {}).get(str(idx), "")))
        label = escape(f"{name or 'P' + str(idx + 1)}  {green:.1f}s")
        parts.append(
            f"<div style='flex:{total:.4f} 1 0;display:flex;min-width:0;{ring}' "
            f"title='Phase {idx + 1}: green {green:.1f}s, yellow {yellow:.1f}s, "
            f"all-red {all_red:.1f}s'>"
            f"<div style='flex:{max(green, .01):.4f} 1 0;background:#dcfce7;color:#14532d;"
            f"padding:.35rem .3rem;text-align:center;font-size:.8rem;font-weight:700;"
            f"overflow:hidden;white-space:nowrap;{_TABULAR}'>{label}</div>"
            f"<div style='flex:{max(yellow, .01):.4f} 1 0;background:#fef3c7' "
            f"title='yellow {yellow:.1f}s'></div>"
            f"<div style='flex:{max(all_red, .01):.4f} 1 0;background:#fee2e2' "
            f"title='all-red {all_red:.1f}s'></div>"
            "</div>"
        )

    state = "written" if accepted else "held — no write to the controller"
    border = "1px solid #cbd5e1" if accepted else "1px dashed #94a3b8"
    opacity = "1" if accepted else ".5"
    bar = "".join(parts)

    approved_html = ""
    approved_rows = _greens(approved or {})
    if approved_rows:
        segments = []
        for idx, green in approved_rows:
            name = str((group_names or {}).get(idx, (group_names or {}).get(str(idx), "")))
            segments.append(
                f"<div style='flex:{max(green, .01):.4f} 1 0;border-top:3px dashed #2563eb;"
                f"text-align:center;font-size:.7rem;color:#475569;overflow:hidden;"
                f"white-space:nowrap;{_TABULAR}' title='approved green {green:.1f}s'>"
                f"{escape(name)} {green:.0f}s</div>"
            )
        approved_html = (
            "<div style='margin-top:.45rem;color:#475569;font-size:.75rem'>"
            "Approved plan still on the controller</div>"
            "<div style='display:flex;gap:3px;height:22px;border:1px dashed #94a3b8;"
            "border-radius:4px;overflow:hidden'>" + "".join(segments) + "</div>"
        )

    return (
        f"<div style='border:{border};border-radius:10px;padding:.7rem;background:#fff;"
        f"opacity:{opacity}'>"
        f"<div style='display:flex;gap:3px;height:44px;border-radius:6px;"
        f"overflow:hidden'>{bar}</div>"
        f"{approved_html}"
        f"<div style='display:flex;justify-content:space-between;margin-top:.45rem;"
        f"color:#475569;font-size:.8rem;{_TABULAR}'>"
        f"<span>cycle {cycle:.1f}s</span><span>{escape(state)}</span></div></div>"
    )


def step(n: str, label: str, value: str, ms: str = "") -> str:
    """One step in the top See -> Count -> Signal rail."""
    timing = (
        f"<span style='color:#64748b;font-size:.8rem;{_TABULAR}'>{escape(ms)}</span>" if ms else ""
    )
    return (
        f"<div style='flex:1 1 0;min-width:0;background:#fff;border:1px solid #e2e8f0;"
        f"border-radius:8px;padding:.5rem .7rem'>"
        f"<div style='color:#2563eb;font-size:.75rem;font-weight:700'>"
        f"{escape(n)} {escape(label)}</div>"
        f"<div style='color:#0f172a;font-size:1.15rem;font-weight:700;{_TABULAR}'>"
        f"{escape(value)}</div>"
        f"{timing}</div>"
    )


def state_sentence(actuation: str, gate_reason: str) -> str:
    """Plain words for a controller write outcome."""
    if actuation == "sent":
        return "The plan was written to the mock controller."
    if actuation == "failed":
        return f"The write failed: {gate_reason or 'unknown reason'}. The approved plan is kept."
    if actuation == "held":
        return f"The plan was held: {gate_reason or 'unknown reason'}. The approved plan is kept."
    if actuation == "shadow":
        return "Shadow run: no write was attempted."
    return "No controller write has happened yet."
