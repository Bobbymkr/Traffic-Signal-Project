"""Video Test: one screen from video feed to green time to controller write.

Reads artifacts produced by scripts/run_video_test.py. No engine internals are
imported here; the UI only polls JSONL written by the CLI process.

Layout follows current Streamlit guidance: native widgets, horizontal bars
that wrap, KPI cards with deltas, progressive disclosure for advanced settings,
and a row-selection dialog for frame detail.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from adaptive_traffic.config.city_profiles import list_city_profiles
from adaptive_traffic.ui._cycle import cycle_strip, state_sentence, step
from adaptive_traffic.ui._facts import get_default_registry, list_registry_models
from adaptive_traffic.ui.theme import ACCENT, heading, tagline

REPO = Path(__file__).resolve().parents[4]
OUT_DIR = REPO / "output" / "video_test" / "ui_run"
RUN_KEY = "video_test_run"
HISTORY_KEY = "video_test_history"
VIDEO_EXTS = {".mp4", ".avi", ".mkv", ".mov"}


def _discover_videos() -> dict[str, Path]:
    found: dict[str, Path] = {}
    for base in (REPO / "data" / "video_inputs", REPO / "data"):
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in VIDEO_EXTS:
                continue
            if any(part in {".git", ".venv", "artifacts"} for part in path.parts):
                continue
            found[str(path.relative_to(REPO))] = path
        if len(found) >= 100:
            break
    return dict(sorted(found.items()))


def _resolve_input(raw: str, suffixes: set[str] | None = None) -> Path | None:
    """Resolve a user-typed path, confined to the project tree.

    Confinement is by resolve()+is_relative_to(REPO) below (plus a per-callsite
    suffix allowlist); CodeQL's path-injection query does not model the helper,
    hence the targeted suppressions on the two flagged lines.
    """
    if not raw.strip():
        return None
    path = Path(raw.strip())
    if not path.is_absolute():
        path = REPO / path
    path = path.resolve()  # codeql[py/path-injection] confined to REPO by the check below
    if not path.is_relative_to(REPO.resolve()):
        return None
    if suffixes is not None and path.suffix.lower() not in suffixes:
        return None
    return (
        path if path.is_file() else None
    )  # codeql[py/path-injection] see _resolve_input docstring


def _read_rows(limit: int = 1000) -> list[dict[str, Any]]:
    path = OUT_DIR / "frames.jsonl"
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:  # a line being written right now
            continue
    return rows


def _read_json(name: str) -> dict[str, Any] | None:
    path = OUT_DIR / name
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _start(cmd: list[str], target: int) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for path in (
        OUT_DIR / "frames.jsonl",
        OUT_DIR / "summary.json",
        OUT_DIR / "report.md",
        OUT_DIR / "latest.jpg",
    ):
        path.unlink(missing_ok=True)
    for thumb in OUT_DIR.glob("frame_*.jpg"):
        thumb.unlink()
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(REPO)
    )
    state = {
        "proc": proc,
        "out": "",
        "err": "",
        "done": False,
        "ok": False,
        "cancelled": False,
        "target": target,
        "started": time.strftime("%H:%M:%S"),
        "recorded": False,
    }

    def worker() -> None:
        out, err = proc.communicate()
        state.update(out=out or "", err=err or "", done=True, ok=proc.returncode == 0)

    threading.Thread(target=worker, daemon=True).start()
    st.session_state[RUN_KEY] = state
    st.session_state["vt_last_shown"] = None
    st.session_state["vt_selected_frame"] = None


def _record_history(state: dict[str, Any], summary: dict[str, Any] | None) -> None:
    if state.get("recorded") or not summary:
        return
    state["recorded"] = True
    check = summary.get("detection_check") or {}
    entry = {
        "time": state.get("started", ""),
        "video": Path(str(summary.get("source", ""))).name,
        "model": Path(str(summary.get("registry", ""))).name,
        "iou": summary.get("iou_threshold", ""),
        "tiles": summary.get("tiles", 1),
        "recall": check.get("recall", "not checked"),
        "verdict": summary.get("verdict", "not checked"),
    }
    history = st.session_state.setdefault(HISTORY_KEY, [])
    history.insert(0, entry)
    del history[5:]


def _controls() -> None:
    st.markdown(heading("signal", "Video Test"), unsafe_allow_html=True)
    st.markdown(
        tagline(
            "MEASURED",
            "One video, one run. Watch the frame, the count, the green time, "
            "and the controller write on this screen.",
        ),
        unsafe_allow_html=True,
    )

    mode = st.segmented_control("View", ("Present", "Operator"), key="vt_mode") or "Present"
    # Advanced settings live in the Operator layer (progressive disclosure).
    advanced = mode == "Operator"
    st.caption(
        "Present shows the decision. Operator adds the advanced settings, the frame "
        "table, and the downloads."
    )

    videos = _discover_videos()
    if videos:
        choice = st.selectbox("Video in the project folder", list(videos), key="vt_video")
        video = videos[choice]
    else:
        video = None
        st.info(
            "No video found under `data/`. Put your clip there, or type a path inside the project."
        )
    typed = st.text_input("Or type a path inside the project", value="", key="vt_path")
    if typed.strip():
        video = _resolve_input(typed, VIDEO_EXTS)
        if video is None:
            st.error("That path is not a file inside this project.")

    cities = list_city_profiles()
    state = st.session_state.get(RUN_KEY)
    with st.container(horizontal=True, wrap=True, vertical_alignment="bottom"):
        city = st.selectbox(
            "City",
            cities,
            index=cities.index("mumbai") if "mumbai" in cities else 0,
            key="vt_city",
        )
        frames = st.slider("Frames", 10, 200, 50, 10, key="vt_frames")
        stride = st.slider("Every Nth frame", 1, 5, 1, key="vt_stride")
        if state is None or state.get("done"):
            run = st.button("Run video", type="primary", key="vt_run")
        else:
            run = False
            if st.button("Stop run", key="vt_stop"):
                state["cancelled"] = True
                proc = state.get("proc")
                if proc is not None and proc.poll() is None:
                    proc.terminate()

    if video is not None:
        st.caption(f"Using: `{video.relative_to(REPO) if video.is_relative_to(REPO) else video}`")

    choices = list_registry_models()
    default_registry = get_default_registry()
    default_label = next(
        (label for label, path in choices.items() if path == default_registry),
        next(iter(choices), "Device default"),
    )
    model_choice = default_label
    iou, tiles, ensemble = 0.6, 1, False
    merge_with = model_choice
    cal_raw, gt_raw, labels_raw, save_frames = "", "", "", 0
    if advanced:
        with st.expander("Detection settings (operator layer)"):
            if choices:
                model_choice = st.selectbox(
                    "Model", list(choices), index=list(choices).index(default_label), key="vt_model"
                )
            else:
                st.info("No model registry with metadata.json was found.")
            iou = st.slider("Box overlap limit", 0.3, 0.8, 0.6, 0.05, key="vt_iou")
            tiles = st.slider("Tile grid (1 = whole frame)", 1, 3, 1, 1, key="vt_tiles")
            ensemble = st.checkbox("Merge a second model", key="vt_ensemble")
            merge_with = model_choice
            if ensemble and len(choices) > 1:
                others = [name for name in choices if name != model_choice]
                merge_with = st.selectbox("Merge with", others, key="vt_merge")
            save_frames = st.slider("Save every Nth frame", 0, 20, 10, 5, key="vt_save")
            st.caption(
                "Tiles and a second model find more vehicles but cost time and precision. "
                "They stay in this layer so Present remains clean."
            )
            cal_raw = st.text_input("Calibration JSON path", key="vt_cal")
            gt_raw = st.text_input("Hand-count CSV path (frame,count)", key="vt_gt")
            labels_raw = st.text_input("YOLO label folder for recall check", key="vt_labels")
            st.caption(
                "Optional. Without label boxes the detection check says 'not checked'. "
                "Without hand counts the verdict stays 'not checked'."
            )

    history = st.session_state.get(HISTORY_KEY, [])
    if history:
        with st.expander("Last runs"):
            st.dataframe(pd.DataFrame(history), width="stretch", hide_index=True)

    if not run:
        return
    if video is None:
        st.error("Choose a video first.")
        return

    cmd = [
        sys.executable,
        str(REPO / "scripts" / "run_video_test.py"),
        "--video",
        str(video),
        "--city",
        city,
        "--max-frames",
        str(frames),
        "--stride",
        str(stride),
        "--iou",
        str(iou),
        "--tiles",
        str(tiles),
        "--out-dir",
        str(OUT_DIR),
    ]
    if save_frames:
        cmd += ["--save-frames", str(save_frames)]
    cmd += ["--registry", choices.get(model_choice, default_registry)]
    if ensemble and merge_with in choices and merge_with != model_choice:
        cmd += ["--ensemble", choices[merge_with]]
    for flag, raw, suffixes in (
        ("--calibration", cal_raw, {".json"}),
        ("--gt-csv", gt_raw, {".csv"}),
        ("--gt-labels-dir", labels_raw, None),
    ):
        resolved = _resolve_input(raw, suffixes)
        if resolved is not None:
            cmd += [flag, str(resolved)]
    _start(cmd, frames)
    st.rerun()


@st.dialog("Frame details")
def _frame_dialog(row: dict[str, Any], summary: dict[str, Any] | None) -> None:
    thumb = row.get("thumbnail")
    path = OUT_DIR / thumb if thumb else None
    if path is not None and path.is_file():
        st.image(
            str(path),
            width="stretch",
            caption="Boxes are measured; the zone outlines are an illustration.",
        )
    st.caption(
        f"Frame {row.get('frame', '-')} · {row.get('detected', 0)} seen · "
        f"{row.get('queued', 0)} waiting · phase {row.get('phase', '-')}"
    )
    explanation = row.get("green_explanation")
    if explanation:
        st.markdown(tagline("SPEC", explanation), unsafe_allow_html=True)
    st.json(
        {
            "counts_by_class": row.get("counts_by_class", {}),
            "greens": row.get("greens", {}),
            "approved_greens": row.get("approved_greens", {}),
            "write": row.get("actuation", ""),
            "gate": row.get("gate_reason", ""),
        }
    )


def _series(rows: list[dict[str, Any]], field: str) -> pd.Series:
    values = [float(r.get(field, 0) or 0) for r in rows[-12:]]
    return pd.Series(values) if values else pd.Series([0.0])


def _kpi_cards(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    last = rows[-1]
    previous = rows[-2] if len(rows) > 1 else None
    seen = _series(rows, "detected")
    queued = _series(rows, "queued")
    greens = _series(rows, "cycle_length")
    cycle_delta = None
    if previous is not None:
        diff = float(last.get("cycle_length", 0)) - float(previous.get("cycle_length", 0))
        cycle_delta = f"{diff:.1f}s"

    def delta(field: str) -> int | None:
        if previous is None:
            return None
        return int(float(last.get(field, 0)) - float(previous.get(field, 0)))

    with st.container(horizontal=True, wrap=True):
        st.metric(
            "Vehicles seen",
            str(last.get("detected", 0)),
            delta=delta("detected"),
            chart_data=seen,
            border=True,
        )
        st.metric(
            "Waiting within 50 m",
            str(last.get("queued", 0)),
            delta=delta("queued"),
            chart_data=queued,
            border=True,
        )
        st.metric(
            "Cycle length",
            f"{float(last.get('cycle_length', 0)):.1f}s",
            delta=cycle_delta,
            chart_data=greens,
            border=True,
        )


def _legend(last: dict[str, Any] | None, summary: dict[str, Any] | None) -> None:
    if not last or not summary:
        return
    colors = summary.get("class_colors", {})
    counts = last.get("counts_by_class", {})
    if not counts:
        return
    dots = "".join(
        f"<span style='margin-right:.7rem;white-space:nowrap'>"
        f"<span style='display:inline-block;width:8px;height:8px;border-radius:50%;"
        f"background:{escape(str(colors.get(name, ACCENT)))};margin-right:.3rem'></span>"
        f"{escape(str(name))} {int(n)}</span>"
        for name, n in sorted(counts.items())
    )
    st.markdown(
        f"<div style='font-size:.8rem;color:#475569;margin-top:.3rem'>{dots}</div>",
        unsafe_allow_html=True,
    )


@st.fragment(run_every=1.0)
def _live_panel() -> None:
    state = st.session_state.get(RUN_KEY)
    rows = _read_rows()
    last = rows[-1] if rows else None
    summary = _read_json("summary.json")
    mode = st.session_state.get("vt_mode", "Present")
    if state is not None and state.get("done"):
        _record_history(state, summary)

    if state is None:
        st.markdown(
            "<div style='background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;"
            "padding:1rem;color:#0f172a'>"
            "<b>Nothing has run yet.</b><br>"
            "Pick a video, press <b>Run video</b>, and watch the frame, the count, "
            "and the green seconds for each frame."
            "</div>",
            unsafe_allow_html=True,
        )
        return

    target = max(1, int(state.get("target", 50)))
    if not state.get("done"):
        st.progress(min(1.0, len(rows) / target))
        st.caption(f"Frame {len(rows)} of {target} · started {state.get('started', '')}")

    if state.get("cancelled"):
        st.warning("Run stopped by the operator.")
    if not state.get("done") and not rows:
        with st.skeleton(height=140):
            st.markdown("Waiting for the first frame…")

    if summary and summary.get("detection_check"):
        check = summary["detection_check"]
        st.markdown(
            tagline(
                "MEASURED",
                f"Labelled boxes: recall {check['recall']:.3f}, "
                f"precision {check['precision']:.3f}, "
                f"{check['tp']}/{check['gt']} vehicles matched.",
            ),
            unsafe_allow_html=True,
        )

    stage = last.get("stage_ms", {}) if last else {}
    st.markdown(
        "<div style='display:flex;gap:.5rem;margin:.5rem 0;flex-wrap:wrap'>"
        + step(
            "01",
            "See",
            str(last.get("detected", "-")) if last else "-",
            f"detect {stage.get('detect', 0):.0f} ms",
        )
        + step(
            "02",
            "Count",
            str(last.get("queued", "-")) if last else "-",
            f"estimate {stage.get('estimate', 0):.1f} ms",
        )
        + step(
            "03",
            "Signal",
            f"{last.get('cycle_length', 0):.0f}s" if last else "-",
            f"decide {stage.get('decide', 0):.1f} ms",
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    with st.container(horizontal=True, wrap=True):
        with st.container(border=True, width="stretch"):
            st.markdown(heading("camera", "Camera view", level=3), unsafe_allow_html=True)
            latest = OUT_DIR / "latest.jpg"
            if latest.exists():
                st.image(
                    str(latest),
                    width="stretch",
                    caption=f"Frame {last.get('frame', '-') if last else '-'} · "
                    f"N/S/W/E = picture zones (illustration); boxes = measured",
                )
            else:
                st.markdown(
                    "<div style='border:1px dashed #94a3b8;border-radius:8px;padding:2rem;"
                    "color:#64748b;text-align:center'>Waiting for the first frame…</div>",
                    unsafe_allow_html=True,
                )
            _legend(last, summary)

        with st.container(border=True, width="stretch"):
            st.markdown(heading("signal", "Green plan", level=3), unsafe_allow_html=True)
            st.markdown(
                tagline(
                    "SPEC",
                    "Segment widths are the real seconds. The dashed band below is "
                    "the plan still on the controller.",
                ),
                unsafe_allow_html=True,
            )
            accepted = bool(last and last.get("actuation") == "sent")
            st.markdown(
                cycle_strip(
                    last.get("greens", {}) if last else {},
                    float(last.get("cycle_length", 0)) if last else 0.0,
                    5.0,
                    2.0,
                    str(last.get("phase", "")) if last else "",
                    accepted,
                    approved=last.get("approved_greens", {}) if last else {},
                    group_names=summary.get("group_names", {}) if summary else {},
                ),
                unsafe_allow_html=True,
            )
            if last:
                sentence = state_sentence(
                    str(last.get("actuation", "")), str(last.get("gate_reason", ""))
                )
                act = str(last.get("actuation", ""))
                if act == "failed":
                    st.error(sentence)
                elif act == "held":
                    st.info(sentence)
                else:
                    st.caption(sentence)
                with st.expander("How this green was made"):
                    st.caption(last.get("green_explanation", "Not recorded for this frame."))
                if mode == "Present":
                    _kpi_cards(rows)

    if mode == "Operator":
        _operator_detail(rows, summary, state)

    if not state.get("done"):
        return
    if state.get("ok"):
        st.success("Run complete. The report and raw rows are below.")
    elif state.get("err"):
        st.error(state["err"][-1200:])

    report = OUT_DIR / "report.md"
    if report.exists():
        with st.expander("Report (Markdown)"):
            st.markdown(report.read_text(encoding="utf-8"))
        st.download_button("Download report.md", data=report.read_bytes(), file_name="report.md")
    for name in ("frames.jsonl", "summary.json"):
        path = OUT_DIR / name
        if path.exists():
            st.download_button(f"Download {name}", data=path.read_bytes(), file_name=name)


def _operator_detail(
    rows: list[dict[str, Any]], summary: dict[str, Any] | None, state: dict[str, Any]
) -> None:
    st.markdown(heading("gauge", "Frames", level=3), unsafe_allow_html=True)
    shown = rows[-10:]
    if shown:
        table = pd.DataFrame(
            [
                {
                    "Frame": r["frame"],
                    "Seen": r["detected"],
                    "Queue": r["queued"],
                    "Phase": r["phase"],
                    "Cycle s": round(float(r["cycle_length"]), 1),
                    "Write": r["actuation"],
                    "Gate": r["gate_reason"],
                }
                for r in shown
            ]
        )
        st.caption("Select a row to inspect that frame.")
        st.dataframe(
            table,
            width="stretch",
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="vt_table_sel",
        )
        selected = st.session_state.get("vt_table_sel", {}).get("rows", [])
        if selected:
            row = shown[selected[0]]
            if st.session_state.get("vt_last_shown") != row["frame"]:
                st.session_state["vt_selected_frame"] = row
                st.session_state["vt_last_shown"] = row["frame"]
    if summary:
        with st.container(horizontal=True, wrap=True):
            st.metric("Writes held", summary.get("held_count", 0), border=True)
            st.metric("Write failures", summary.get("failed_count", 0), border=True)
            st.metric("Avg detect ms", summary.get("avg_detect_ms", 0), border=True)
            st.metric("Avg decide ms", summary.get("avg_decide_ms", 0), border=True)
        verdict = summary.get("verdict")
        if verdict is None or verdict == "not checked":
            st.caption(
                "Shadow verdict: not checked. No hand counts were supplied, "
                "so no accuracy claim is made."
            )
        else:
            st.caption(f"Shadow verdict: {verdict}.")

    frame_row = st.session_state.pop("vt_selected_frame", None)
    if frame_row is not None:
        _frame_dialog(frame_row, summary)


def show_video_test() -> None:
    st.session_state.setdefault(HISTORY_KEY, [])
    st.session_state.setdefault("vt_mode", "Present")
    st.session_state.setdefault("vt_last_shown", None)
    st.session_state.setdefault("vt_selected_frame", None)
    _controls()
    _live_panel()
