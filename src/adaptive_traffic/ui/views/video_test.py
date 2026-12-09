"""Video Test: one screen from video feed to green time to controller write.

Reads artifacts produced by scripts/run_video_test.py. No engine internals are
imported here; the UI only polls JSONL written by the CLI process.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from adaptive_traffic.config.city_profiles import list_city_profiles
from adaptive_traffic.ui._cycle import cycle_strip, state_sentence, step
from adaptive_traffic.ui.theme import ACCENT, BAD, OK, card, heading, tagline

REPO = Path(__file__).resolve().parents[4]
OUT_DIR = REPO / "output" / "video_test" / "ui_run"
RUN_KEY = "video_test_run"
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


def _resolve_input(raw: str) -> Path | None:
    if not raw.strip():
        return None
    path = Path(raw.strip())
    if not path.is_absolute():
        path = REPO / path
    path = path.resolve()
    if not path.is_relative_to(REPO.resolve()):
        return None
    return path if path.is_file() else None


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


def _start(cmd: list[str]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("frames.jsonl", "summary.json", "report.md", "latest.jpg"):
        (OUT_DIR / name).unlink(missing_ok=True)
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(REPO)
    )
    state = {"proc": proc, "out": "", "err": "", "done": False, "ok": False, "cancelled": False}

    def worker() -> None:
        out, err = proc.communicate()
        state.update(out=out or "", err=err or "", done=True, ok=proc.returncode == 0)

    threading.Thread(target=worker, daemon=True).start()
    st.session_state[RUN_KEY] = state


def _controls() -> None:
    st.markdown(
        heading("signal", "Video Test"),
        unsafe_allow_html=True,
    )
    st.markdown(
        tagline(
            "MEASURED",
            "One video, one run. Watch the frame, the count, the green time, and the "
            "controller write on this screen.",
        ),
        unsafe_allow_html=True,
    )

    mode = st.radio("View", ("Present", "Operator"), horizontal=True, key="vt_mode")
    st.caption(
        "Present hides the detail. Operator adds the frame table, latencies, and downloads."
        if mode == "Present"
        else "Operator view: same run, full detail."
    )

    videos = _discover_videos()
    if videos:
        choice = st.selectbox("Video in the project folder", list(videos))
        video = videos[choice]
    else:
        video = None
        st.info(
            "No video found under `data/`. Put your clip there, or type a path inside the project."
        )
    typed = st.text_input("Or type a path inside the project", value="", key="vt_path")
    if typed.strip():
        video = _resolve_input(typed)
        if video is None:
            st.error("That path is not a file inside this project.")

    cities = list_city_profiles()
    city = st.selectbox(
        "City (timing limits and per-class seconds)",
        cities,
        index=cities.index("mumbai") if "mumbai" in cities else 0,
        key="vt_city",
    )
    cols = st.columns(2)
    with cols[0]:
        frames = st.slider("Frames to process", 10, 200, 50, 10, key="vt_frames")
    with cols[1]:
        stride = st.slider("Process every Nth frame", 1, 5, 1, key="vt_stride")

    with st.expander("Detection settings, calibration and hand counts"):
        model_choice = st.selectbox(
            "Model",
            ("Device default", "TrafficCAM fine-tune"),
            key="vt_model",
        )
        iou = st.slider("Box overlap limit", 0.3, 0.8, 0.6, 0.05, key="vt_iou")
        tiles = st.slider("Tile grid (1 = whole frame)", 1, 3, 1, 1, key="vt_tiles")
        ensemble = st.checkbox("Merge a second model", key="vt_ensemble")
        st.caption(
            "TrafficCAM fine-tune finds more vehicles on flyover footage. "
            "The device default stays canonical for a stop-line camera. "
            "Tiles give distant vehicles more pixels but take longer."
        )
        cal_raw = st.text_input("Calibration JSON path (arrives with the video)", key="vt_cal")
        gt_raw = st.text_input("Hand-count CSV path (frame,count)", key="vt_gt")
        labels_raw = st.text_input("YOLO label folder for recall check", key="vt_labels")
        st.caption(
            "Calibration, hand counts and label boxes are optional. "
            "Without them the verdict and detection check stay 'not checked'."
        )

    state = st.session_state.get(RUN_KEY)
    if state is None or state.get("done"):
        if st.button("Run video", type="primary", key="vt_run"):
            if video is None:
                st.error("Choose a video first.")
            else:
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
                if model_choice == "TrafficCAM fine-tune":
                    cmd += ["--registry", "models/registry/india-yolov8n-trafficcam"]
                    if ensemble:
                        cmd += ["--ensemble", "models/registry/india-yolov8n-final"]
                if ensemble and model_choice != "TrafficCAM fine-tune":
                    cmd += ["--ensemble", "models/registry/india-yolov8n-trafficcam"]
                for flag, raw in (
                    ("--calibration", cal_raw),
                    ("--gt-csv", gt_raw),
                    ("--gt-labels-dir", labels_raw),
                ):
                    resolved = _resolve_input(raw)
                    if resolved is not None:
                        cmd += [flag, str(resolved)]
                _start(cmd)
                st.rerun()
    else:
        if st.button("Stop run", key="vt_stop"):
            state["cancelled"] = True
            proc = state.get("proc")
            if proc is not None and proc.poll() is None:
                proc.terminate()


@st.fragment(run_every=1.0)
def _live_panel() -> None:
    state = st.session_state.get(RUN_KEY)
    rows = _read_rows()
    last = rows[-1] if rows else None
    summary = _read_json("summary.json")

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
        "<div style='display:flex;gap:.5rem;margin:.5rem 0'>"
        + step(
            "01",
            "See",
            str(last.get("detected", "—")) if last else "—",
            f"detect {stage.get('detect', 0):.0f} ms",
        )
        + step(
            "02",
            "Count",
            str(last.get("queued", "—")) if last else "—",
            f"estimate {stage.get('estimate', 0):.1f} ms",
        )
        + step(
            "03",
            "Signal",
            f"{last.get('cycle_length', 0):.0f}s" if last else "—",
            f"decide {stage.get('decide', 0):.1f} ms",
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    if state is None:
        st.markdown(
            "<div style='background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;"
            "padding:1rem;color:#0f172a'>"
            "<b>Nothing has run yet.</b><br>"
            "Pick a video in the project folder and press <b>Run video</b>. "
            "You will see the picture, the vehicle count, and the green seconds for each frame."
            "</div>",
            unsafe_allow_html=True,
        )
        return

    if state.get("cancelled"):
        st.warning("Run stopped by the operator.")

    monitor, plan = st.columns([1, 1])
    with monitor:
        st.markdown(heading("camera", "Camera view", level=3), unsafe_allow_html=True)
        latest = OUT_DIR / "latest.jpg"
        if latest.exists():
            st.image(
                str(latest),
                width="stretch",
                caption=f"Frame {last.get('frame', '-') if last else '-'}",
            )
        else:
            st.markdown(
                "<div style='border:1px dashed #94a3b8;border-radius:8px;padding:2rem;"
                "color:#64748b;text-align:center'>Waiting for the first frame…</div>",
                unsafe_allow_html=True,
            )

    with plan:
        st.markdown(heading("signal", "Green plan", level=3), unsafe_allow_html=True)
        st.markdown(
            tagline(
                "SPEC",
                "Green = 2s startup + vehicles × per-class seconds. "
                "Widths below are the real seconds.",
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
            ),
            unsafe_allow_html=True,
        )
        if last:
            greens = [float(v) for v in last.get("greens", {}).values()]
            st.markdown(
                state_sentence(str(last.get("actuation", "")), str(last.get("gate_reason", ""))),
                unsafe_allow_html=True,
            )
            if st.session_state.get("vt_mode") == "Present":
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.markdown(
                        card(
                            "Vehicles seen", str(last["detected"]), "in this frame", ACCENT, "car"
                        ),
                        unsafe_allow_html=True,
                    )
                with c2:
                    st.markdown(
                        card("Waiting", str(last["queued"]), "within 50 m", ACCENT, "pulse"),
                        unsafe_allow_html=True,
                    )
                with c3:
                    tone = OK if accepted else BAD
                    st.markdown(
                        card(
                            "Total green",
                            f"{sum(greens):.1f}s",
                            f"cycle {last['cycle_length']:.1f}s",
                            tone,
                            "signal",
                        ),
                        unsafe_allow_html=True,
                    )
            else:
                _operator_detail(rows, summary, state)

    if not state.get("done"):
        st.caption("Run in progress — this panel refreshes every second.")
        return

    if state.get("ok"):
        st.success("Run complete. Report and raw rows are below.")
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
    st.markdown(heading("gauge", "Last 10 frames", level=3), unsafe_allow_html=True)
    if rows:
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
                for r in rows[-10:]
            ]
        )
        st.dataframe(table, width="stretch", hide_index=True)
    if summary:
        c1, c2 = st.columns(2)
        with c1:
            st.metric("Writes held", summary.get("held_count", 0))
            st.metric("Write failures", summary.get("failed_count", 0))
        with c2:
            st.metric("Avg detect ms", summary.get("avg_detect_ms", 0))
            st.metric("Avg decide ms", summary.get("avg_decide_ms", 0))
        verdict = summary.get("verdict")
        if verdict is None or verdict == "not checked":
            st.caption(
                "Shadow verdict: not checked. No hand counts were supplied, "
                "so no accuracy claim is made."
            )
        else:
            st.caption(f"Shadow verdict: {verdict}.")


def show_video_test() -> None:
    _controls()
    _live_panel()
