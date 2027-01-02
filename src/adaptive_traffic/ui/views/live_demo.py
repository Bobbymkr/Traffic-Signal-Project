"""Live Interactive Demo Page.

Two clearly separate things, never mixed:
  1. Simulated junction  - slider-driven, ILLUSTRATION (a model, not a measurement)
  2. Real pipeline       - real detector on real traffic photos, MEASURED
The simulator sliders never touch the real run; the real run never pretends to
be driven by the sliders.
"""

import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

try:
    import altair as alt
    import streamlit as st
except ModuleNotFoundError:  # optional [ui] extra; pure plan helpers stay importable in CI
    alt = None

    class _MissingStreamlit:
        @staticmethod
        def fragment(**_kwargs):
            return lambda fn: fn

        def __getattr__(self, name: str):
            raise RuntimeError(f"streamlit.{name} requires the [ui] optional dependencies")

    st = _MissingStreamlit()

from adaptive_traffic.ui._facts import get_eval_facts
from adaptive_traffic.ui.theme import ACCENT, OK, card, heading, svg, tagline

HISTORY_KEY = "run_history"
RUN_KEY = "run_state"

# Cardinal approaches first, diagonals added as N grows. Grouping is the
# engine default (_default_compatibility_groups): only N-S and E-W pair up,
# every other approach (incl. all diagonals) is served as its own group.
# shortcut: N capped at 8, the compass points Direction can name; upgrade by
# extending the Direction enum if a >8-way junction ever needs modelling.
_APPROACH_ORDER = [
    "north",
    "south",
    "east",
    "west",
    "north_east",
    "south_west",
    "south_east",
    "north_west",
]
_SLIDER_DEFAULTS = [30, 15, 10, 5, 20, 10, 5, 10]


def _approach_names(n_approaches: int) -> list[str]:
    if not 3 <= n_approaches <= len(_APPROACH_ORDER):
        raise ValueError(f"demo supports 3..{len(_APPROACH_ORDER)} approaches, got {n_approaches}")
    return _APPROACH_ORDER[:n_approaches]


def _demo_plan(n_approaches: int, rates, city: str) -> dict:
    """Simulated-junction plan via the production decide path.

    ``rates`` are vehicles/min per approach; the demo treats 1 minute of
    arrivals as the queued count fed to the engine (stated on-page), so
    greens/ceilings are the real DemandShareCap outputs, not demo math.
    """
    names = _approach_names(n_approaches)
    if len(rates) != len(names):
        raise ValueError(f"expected {len(names)} rates, got {len(rates)}")
    # Lazy imports, mirroring ui/replay.py: the UI page must not pay engine
    # import cost (or cycles) at module load.
    from adaptive_traffic.config.city_profile import get_city_profile
    from adaptive_traffic.core.analytics.queue_estimator import LaneQueue, QueueEstimate
    from adaptive_traffic.core.closed_loop import create_loop, decide, inject_estimate

    profile = get_city_profile(city)
    sim, ix_id = create_loop(city_profile=profile, intersection_config={"approaches": names})
    ix = sim.intersections[ix_id]
    rate_by_name = dict(zip(names, rates))
    by_direction = {}
    by_class = {}
    for name in names:
        count = int(round(float(rate_by_name[name])))
        by_direction[name] = LaneQueue(
            lane_id=f"{name}_0",
            direction=name,
            vehicle_count=count,
            total_length_m=count * 7.0,
            avg_spacing_m=7.0,
            confidence=1.0,
        )
        by_class[name] = {"car": count} if count else {}
    estimate = QueueEstimate(
        intersection_id=ix_id,
        timestamp=0.0,
        lanes=list(by_direction.values()),
        by_direction=by_direction,
        total_vehicles=sum(q.vehicle_count for q in by_direction.values()),
        total_length_m=sum(q.total_length_m for q in by_direction.values()),
        by_class=by_class,
    )
    inject_estimate(sim, ix_id, estimate)
    plan = decide(sim, ix_id)

    groups = []
    for i, group in enumerate(ix.compatibility_groups):
        demand = int(plan["demands"][i])
        ceiling = float(plan["ceilings"][i])
        groups.append(
            {
                "idx": i,
                "label": " + ".join(d.value.replace("_", " ").title() for d in group),
                "demand": demand,
                "rate": sum(float(rate_by_name[d.value]) for d in group),
                "share": float(plan["shares"][i]),
                "ceiling": ceiling,
                "raw_green": float(plan["raw_greens"][i]),
                "green": float(plan["greens"][i]),
                "clamped": bool(demand > 0 and plan["raw_greens"][i] > ceiling + 1e-9),
            }
        )
    bounds = profile.signal_bounds
    return {
        "groups": groups,
        "city": profile.name,
        "min_green": float(bounds.min_green),
        "city_max": float(bounds.max_green),
        "cycle_budget_s": float(sim.cycle_budget_s),
        "lost_s_per_group": float(bounds.yellow + bounds.all_red),
    }


def show_live_demo():
    """Display live interactive demo"""
    st.markdown(
        f"<h1 class='main-header'>{svg('pulse', 32, ACCENT)} Live Demo</h1>",
        unsafe_allow_html=True,
    )

    st.markdown(
        """
    <div class="explanation-box">
    Two separate things on this page: a <b>simulated junction</b> you drive with the sliders,
    and the <b>real pipeline</b> that reads real traffic photos and plans real green time.
    The simulation is an illustration. The pipeline output is measured.
    </div>
    """,
        unsafe_allow_html=True,
    )

    _run_panel()

    st.markdown("---")

    controls, output = st.columns([1, 2])

    with controls:
        st.markdown(heading("signal", "Simulated junction"), unsafe_allow_html=True)
        st.markdown(
            tagline("ILLUSTRATION", "Move a slider and the junction re-plans instantly."),
            unsafe_allow_html=True,
        )
        st.markdown("**Junction shape**")
        n_approaches = int(st.number_input("Approaches (N)", 3, len(_APPROACH_ORDER), 4, step=1))
        names = _approach_names(n_approaches)

        st.markdown("**Traffic demand (vehicles/min)**")
        rates = [
            st.slider(
                name.replace("_", " ").title(),
                0,
                50,
                _SLIDER_DEFAULTS[i],
                5,
                key=f"demo_rate_{n_approaches}_{name}",
            )
            for i, name in enumerate(names)
        ]

        st.markdown("---")
        st.markdown("**Timing policy**")
        controller = st.selectbox(
            "Policy",
            ["Adaptive (weighted + clockwise)", "Fixed time (baseline)"],
            index=0,
        )
        st.caption(
            "Adaptive greens/ceilings come from the production demand-share cap. "
            "Clockwise is the default order. 1 minute of arrivals is shown as the queue."
        )
        horizon = st.slider("Sim horizon (minutes)", 1, 10, 5)

    with output:
        st.markdown(heading("gauge", "Simulator output"), unsafe_allow_html=True)

        fixed = controller.startswith("Fixed")
        plan = _demo_plan(n_approaches, rates, _pipeline_config()["city"])
        groups = [{**g, "green": 30.0, "clamped": False} if fixed else g for g in plan["groups"]]
        cycle_time = sum(g["green"] for g in groups) + len(groups) * plan["lost_s_per_group"]
        if fixed:
            st.caption("Fixed baseline: every group gets 30s; no adaptive ceiling applies.")
        else:
            st.caption(
                f"Ceiling per group = demand-share cap inside "
                f"{plan['min_green']:.0f}–{plan['city_max']:.0f}s city bounds "
                f"({plan['city']}), from a {plan['cycle_budget_s']:.0f}s cycle budget."
            )

        accents = [OK, ACCENT]
        for row_start in range(0, len(groups), 3):
            cols = st.columns(min(3, len(groups) - row_start))
            for col, g in zip(cols, groups[row_start : row_start + 3]):
                if g["demand"] <= 0:
                    sub = "no demand — skipped"
                elif fixed:
                    sub = f"{g['demand']} veh · fixed 30s"
                else:
                    sub = (
                        f"{g['demand']} veh · share {g['share']:.0%} · "
                        f"ceiling {g['ceiling']:.0f}s" + (" · clamped" if g["clamped"] else "")
                    )
                with col:
                    st.markdown(
                        card(
                            g["label"],
                            f"{g['green']:.0f}s Green",
                            sub,
                            accents[g["idx"] % len(accents)],
                            "signal",
                        ),
                        unsafe_allow_html=True,
                    )

        ev = get_eval_facts()
        st.markdown(
            tagline(
                "MEASURED",
                f"On the eval matrix the adaptive plan cut waiting by {ev['wait_band']} "
                f"in {ev['wins_11']} scenes.",
            ),
            unsafe_allow_html=True,
        )

        st.markdown(heading("pulse", "Queue length over time"), unsafe_allow_html=True)
        time_steps = np.arange(0, horizon * 60, 10)
        chart_rows = {"Time (s)": [], "Queue Length": [], "Direction": []}
        for g in groups:
            cycles = time_steps // cycle_time if cycle_time > 0 else time_steps * 0
            queue = np.maximum(0, g["rate"] * time_steps / 60 - g["green"] * cycles)
            chart_rows["Time (s)"].append(time_steps)
            chart_rows["Queue Length"].append(queue)
            chart_rows["Direction"].append(np.array([g["label"]] * len(time_steps)))
        queue_df = pd.DataFrame(
            {
                "Time (s)": np.concatenate(chart_rows["Time (s)"]),
                "Queue Length": np.concatenate(chart_rows["Queue Length"]),
                "Direction": np.concatenate(chart_rows["Direction"]),
            }
        )

        queue_chart = (
            alt.Chart(queue_df)
            .mark_area(opacity=0.5, stroke="white", strokeWidth=1)
            .encode(
                x="Time (s):Q",
                y="Queue Length:Q",
                color=alt.Color("Direction:N"),
                tooltip=["Time (s):Q", "Queue Length:Q", "Direction:N"],
            )
            .properties(height=300, title="Simulated queue lengths (illustration)")
        )

        st.altair_chart(queue_chart, width="stretch")

    st.caption("The real pipeline run is at the top of this page; the sliders do not drive it.")


def _pipeline_config() -> dict:
    """Values set on the Settings page, with the demo defaults as fallback."""
    s = st.session_state
    return {
        "city": s.get("city", "mumbai"),
        "conf": s.get("det_conf", 0.45),
        "frames": s.get("run_frames", 8),
        "closed_frames": s.get("run_closed_frames", 3),
        "registry": s.get("model_registry", "models/registry/india-yolov8n-final"),
        "backend": s.get("run_backend", "onnx"),
    }


def get_run_history() -> list:
    """Past real-pipeline runs in this session (newest first)."""
    return st.session_state.get(HISTORY_KEY, [])


def _show_run_status():
    """Last-run status so the reviewer always knows how fresh the numbers are."""
    history = get_run_history()
    if not history:
        st.markdown(
            tagline(
                "MEASURED",
                "No real run yet in this session. Press the button above to run the pipeline.",
            ),
            unsafe_allow_html=True,
        )
        return
    last = history[0]
    c1, c2 = st.columns([2, 3])
    with c1:
        st.markdown(
            card(
                "Last run",
                last["time"],
                f"{last['city']} · {last.get('footage', 'unknown')} · {last['summary']}",
                OK if last["ok"] else "#dc2626",
                "pulse",
            ),
            unsafe_allow_html=True,
        )
        if "fallback" in last.get("footage", ""):
            st.warning(
                f"No {last['city']} footage in the repo, so this run used the fallback pool."
            )
    with c2:
        st.markdown("**Run history (this session)**")
        rows = [
            {"time": "", "city": "", "footage": "unknown", "summary": "", "ok": False, **h}
            for h in history
        ]
        st.dataframe(
            pd.DataFrame(rows)[["time", "city", "footage", "summary", "ok"]],
            width="stretch",
            hide_index=True,
        )


def _parse_run(stdout: str, city: str, ok: bool) -> dict:
    """Turn the demo script output into one history row."""
    cars = re.search(r"AI result: (\d+) photos, ([\d.]+) per second, (\d+) cars found", stdout)
    loop = re.search(r"Loop: actuated=(\d+)/(\d+)", stdout)
    source = re.search(r"Frames: \d+ from (\S+)", stdout)
    footage = re.search(r"\[city=\S+ footage=(.+?)\]", stdout)
    parts = []
    if cars:
        parts.append(f"{cars.group(3)} cars in {cars.group(1)} photos")
    if loop:
        parts.append(f"{loop.group(1)}/{loop.group(2)} actuated")
    return {
        "time": time.strftime("%H:%M:%S"),
        "city": city,
        "footage": footage.group(1) if footage else "unknown",
        "summary": ", ".join(parts) or ("completed" if ok else "failed"),
        "source": source.group(1) if source else "unknown",
        "ok": ok,
    }


def _start_run(cfg: dict) -> None:
    """Start the real pipeline in a worker thread so the page stays responsive."""
    repo = Path(__file__).resolve().parents[4]
    cmd = [
        sys.executable,
        str(repo / "scripts/demo_sgp.py"),
        "--city",
        str(cfg["city"]),
        "--max-frames",
        str(cfg["frames"]),
        "--closed-frames",
        str(cfg["closed_frames"]),
        "--conf",
        str(cfg["conf"]),
        "--registry",
        str(cfg["registry"]),
        "--backend",
        str(cfg["backend"]),
    ]
    state = {"proc": None, "out": "", "err": "", "ok": False, "done": False, "cancelled": False}

    def worker():
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(repo)
        )
        state["proc"] = proc
        out, err = proc.communicate()
        state.update(
            out=out or "",
            err=err or "",
            ok=proc.returncode == 0,
            done=True,
            cancelled=state["cancelled"],
        )

    threading.Thread(target=worker, daemon=True).start()
    st.session_state[RUN_KEY] = state


def _record_run(state: dict, city: str) -> None:
    """Store a finished run in the history (once)."""
    if state.get("recorded"):
        return
    state["recorded"] = True
    history = get_run_history()
    st.session_state[HISTORY_KEY] = [
        _parse_run(state["out"], city, state["ok"]),
        *history,
    ][:5]


@st.fragment(run_every=1.0)
def _run_panel():
    """The real-pipeline panel: status, run/cancel, output. Refreshes every second."""
    st.session_state.setdefault(RUN_KEY, None)
    cfg = _pipeline_config()
    state = st.session_state[RUN_KEY]

    st.markdown(heading("cpu", "Real pipeline on real traffic photos"), unsafe_allow_html=True)
    st.markdown(
        tagline(
            "MEASURED",
            "Real detector, real queue estimator, real signal plan, on real Indian "
            "CCTV frames from the selected city where footage exists (BMD-45 is the "
            "training set, not the demo footage).",
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        f"Config in effect: city **{cfg['city']}**, confidence **{cfg['conf']}**, "
        f"registry **{cfg['registry']}**, backend **{cfg['backend']}**, "
        f"photos **{cfg['frames']}** (change it on the Settings page)."
    )

    if state is None:
        if st.button("Run real pipeline (photos to AI to green)", type="primary"):
            _start_run(cfg)
        st.caption("Usually a few seconds; longer the first time while the model warms up.")
        _show_run_status()
        return

    if not state["done"]:
        st.markdown(
            tagline("MEASURED", "Pipeline running - the page stays responsive."),
            unsafe_allow_html=True,
        )
        if st.button("Cancel run", key="cancel_run"):
            state["cancelled"] = True
            proc = state.get("proc")
            if proc and proc.poll() is None:
                proc.terminate()
        return

    _record_run(state, str(cfg["city"]))
    if not state.get("notified"):
        state["notified"] = True
        st.rerun()  # full rerun so the sidebar "last real run" badge refreshes
    if state.get("cancelled"):
        st.warning("Run cancelled by the operator.")
    elif state["ok"]:
        st.success("Real loop complete: photos, AI, queue, green, mock signal.")
    else:
        st.error("Loop failed - the output above shows why (never hidden).")
    st.code(state["out"][-4000:] or "(no output)", language="text")
    if not state["ok"] and state["err"]:
        st.code(state["err"][-2000:], language="text")
    if st.button("Run again", key="run_again"):
        st.session_state[RUN_KEY] = None
    _show_run_status()
