"""One-command video test: video -> counts -> green time -> report.

Writes four artifacts into --out-dir while the run is in progress:

  latest.jpg    last processed frame, with detection boxes and a timecode
  frames.jsonl  one outcome per frame, flushed immediately (the UI polls this)
  summary.json  final counts / timing / actuation summary
  report.md     presentable one-page report

No new signal logic: every number comes from core.closed_loop.run_frame.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
SHARED = REPO / "playground" / "shared"
for path in (SRC, SHARED, Path(__file__).resolve().parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import cv2  # noqa: E402
from detection_score import pred_boxes, read_yolo_boxes, score_frame  # noqa: E402
from footage import read_gt_csv  # noqa: E402

from adaptive_traffic.adapters import create_ntcip_adapter  # noqa: E402
from adaptive_traffic.config.city_profile import get_city_profile  # noqa: E402
from adaptive_traffic.config.class_catalog import load_catalog  # noqa: E402
from adaptive_traffic.config.device_tier import read_tier  # noqa: E402
from adaptive_traffic.core.analytics.queue_estimator import QueueEstimator  # noqa: E402
from adaptive_traffic.core.closed_loop import create_loop  # noqa: E402
from adaptive_traffic.core.control.policies import HeadwayTable  # noqa: E402
from adaptive_traffic.core.detection.adapters_tiled import (  # noqa: E402
    EnsembleDetector,
    TiledDetector,
)
from adaptive_traffic.core.detection.base import DetectorPort  # noqa: E402
from adaptive_traffic.core.pipeline import StagedPipeline  # noqa: E402
from adaptive_traffic.core.shadow import summarize  # noqa: E402
from adaptive_traffic.core.video_runner import run_video_stream  # noqa: E402

# One colour per class, sourced from configs/classes.yaml and sent to the UI
# through summary.json. No colour is typed by hand in the script.
CLASS_COLORS: dict[str, str] = dict(load_catalog()["colors"])


def _bgr(value: str) -> tuple[int, int, int]:
    text = value.lstrip("#")
    return int(text[4:6], 16), int(text[2:4], 16), int(text[0:2], 16)


_BGR_COLORS = {key: _bgr(value) for key, value in CLASS_COLORS.items()}


def explain_green(class_counts: Mapping[str, int], headways: HeadwayTable, startup_s: float) -> str:
    """Plain-English derivation of the unclamped green for one frame."""
    parts = []
    for name, count in sorted(class_counts.items()):
        seconds = headways.get(name)
        parts.append(f"{count} {name} x {seconds:g}s")
    total = startup_s + sum(int(n) * headways.get(name) for name, n in class_counts.items())
    return f"{startup_s:g}s startup + " + " + ".join(parts) + f" = {total:.1f}s before cap"


def make_row(idx: int, outcome: Mapping[str, Any], class_counts: Mapping[str, int]) -> dict:
    """One JSONL row. Keys match the shadow gate's expected shape."""
    return {
        "frame": int(idx),
        "detected": int(outcome.get("detected", 0)),
        "queued": int(outcome.get("queued", 0)),
        "injected": outcome.get("injected", {}),
        "demands": list(outcome.get("demands", [])),
        "phase": outcome.get("phase", ""),
        "mode": outcome.get("mode", ""),
        "greens": {str(k): float(v) for k, v in (outcome.get("greens") or {}).items()},
        "cycle_length": float(outcome.get("cycle_length", 0.0)),
        "actuation": outcome.get("actuation", ""),
        "gate_reason": outcome.get("gate_reason", ""),
        "sensing": outcome.get("sensing", ""),
        "authority": outcome.get("authority", ""),
        "roi_miss_ratio": float(outcome.get("roi_miss_ratio", 0.0)),
        "counts_by_class": dict(class_counts),
        "stage_ms": dict(outcome.get("stage_ms") or {}),
        "recommended": outcome.get("recommended"),
        "actual": outcome.get("actual"),
        "would_hold_reason": outcome.get("would_hold_reason", "none"),
    }


def build_verdict(rows: list[dict], gt_csv: str | None, min_green_s: float) -> dict | None:
    """Shadow verdict only when hand counts genuinely cover the run."""
    if not gt_csv or not rows:
        return None
    gt_map = read_gt_csv(gt_csv)
    # Ground-truth names vary: "0", "frame0", or "BLR_<ts>_frame0.jpg".
    # Index by the trailing frame number so all three resolve the same way.
    by_number: dict[int, int] = {}
    for name, count in gt_map.items():
        stem = name
        for ext in (".jpg", ".jpeg", ".png"):
            if stem.lower().endswith(ext):
                stem = stem[: -len(ext)]
                break
        tail = stem.rsplit("frame", 1)[-1] if "frame" in stem else stem
        try:
            by_number[int(tail)] = int(count)
        except ValueError:
            continue
    gt: list[int] = []
    matched = 0
    for row in rows:
        value = by_number.get(int(row["frame"]))
        if value is None:
            gt.append(0)
        else:
            gt.append(value)
            matched += 1
    if matched < max(1, len(rows) // 2):
        return None
    return summarize(rows, gt, min_green_s=min_green_s)


def build_report(
    rows: list[dict],
    summary: Mapping[str, Any],
    city: str,
    source: str,
    verdict: dict | None,
    detection_check: dict | None = None,
) -> str:
    """Markdown report. Every number is read from the run, never invented."""
    out = [
        "# Video test report",
        "",
        f"Source: `{source}`  ",
        f"City: **{city}**  ",
        f"Model: `{summary.get('registry', 'unknown')}`  ",
        f"Box overlap limit: {summary.get('iou_threshold', 'unknown')}  ",
        f"Tile grid: {summary.get('tiles', 1)}  ",
        "Phases: "
        + ", ".join(f"P{int(k) + 1}={v}" for k, v in sorted(summary.get("group_names", {}).items()))
        + "  ",
        f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "",
        "> MEASURED - all values below come from the processed video frames.",
        "",
        "## Run",
        "",
        "| Item | Value |",
        "|---|---:|",
    ]
    for key, label in (
        ("frames_read", "Frames read"),
        ("frames_sampled", "Frames processed"),
        ("frames_dropped", "Frames dropped"),
        ("total_detections", "Vehicles detected"),
        ("actuated_count", "Frames with a write"),
        ("reconnects", "Reconnects"),
        ("avg_detect_ms", "Avg detect (ms)"),
        ("avg_estimate_ms", "Avg estimate (ms)"),
        ("avg_decide_ms", "Avg decide (ms)"),
        ("held_count", "Writes held"),
        ("failed_count", "Write failures"),
    ):
        out.append(f"| {label} | {summary.get(key, 0)} |")

    out += [
        "",
        "## Per frame",
        "",
        "| Frame | Detected | Queued | Demands | Phase | Greens (s) | Cycle (s) "
        "| Write | Green build |",
        "|---:|---:|---:|---|---|---|---:|---|---|",
    ]
    for row in rows:
        greens = ", ".join(f"P{int(k) + 1}={float(v):.1f}" for k, v in row["greens"].items())
        out.append(
            f"| {row['frame']} | {row['detected']} | {row['queued']} | "
            f"{row['demands']} | {row['phase']} | {greens or '-'} | "
            f"{row['cycle_length']:.1f} | {row['actuation'] or '-'} | "
            f"{row.get('green_explanation', '-')} |"
        )

    out += ["", "## Detection check", ""]
    if detection_check is None:
        out.append(
            "Label boxes were not supplied. **Detection check: not checked.** "
            "No detection accuracy claim is made."
        )
    else:
        out.append(
            f"Matched **{detection_check['tp']} of {detection_check['gt']}** labelled vehicles "
            f"at box IoU 0.5 (recall {detection_check['recall']:.3f}, "
            f"precision {detection_check['precision']:.3f}, "
            f"false positives {detection_check['fp']})."
        )
        out.append(
            "Label boxes count every visible vehicle, not only the queue zone, so recall "
            "here measures detection quality, not queue accuracy."
        )

    out += ["", "## Gate", ""]
    if verdict is None:
        out.append(
            "Hand counts were not supplied. **Verdict: not checked.** No accuracy claim is made."
        )
    else:
        out.append(
            f"Verdict: **{verdict['verdict']}**. Queue RMSE {verdict['queue_rmse']}, "
            f"starved approaches {verdict['starvation_violations']}, "
            f"would have held {verdict['would_have_held']}."
        )
        if verdict.get("reasons"):
            out.append("Reasons: " + ", ".join(verdict["reasons"]))
    return "\n".join(out) + "\n"


class _RecordingDetector:
    """Keep the last detections so the frame image can show boxes."""

    def __init__(self, inner: Any):
        self.inner = inner
        self.last: list[Any] = []

    def detect(self, frame: Any) -> Any:
        result = self.inner.detect(frame)
        raw = getattr(result, "detections", result)
        self.last = list(raw or [])
        return result


def _draw_frame(
    frame: Any, detections: list[Any], timecode: str, target: Path, show_zones: bool = True
) -> None:
    img = frame.copy()
    oh, ow = img.shape[:2]
    if ow > 960:
        scale = 960 / ow
        img = cv2.resize(img, (960, int(oh * scale)))
        sx, sy = scale, scale
    else:
        sx, sy = 1.0, 1.0
    h, w = img.shape[:2]

    if show_zones:
        # These are the estimator's picture-position buckets, not calibration.
        overlay = np.zeros_like(img)
        third = h // 3
        zones = {
            "N": (0, 0, w, third),
            "S": (0, 2 * third, w, h),
            "W": (0, third, w // 2, 2 * third),
            "E": (w // 2, third, w, 2 * third),
        }
        for x1, y1, x2, y2 in zones.values():
            cv2.rectangle(overlay, (x1, y1), (x2, y2), (90, 90, 90), 1)
        img = cv2.addWeighted(overlay, 0.8, img, 1.0, 0)
        for name, (x1, y1, _, _) in zones.items():
            tx, ty = x1 + 8, max(20, y1 + 22)
            cv2.putText(
                img, name, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA
            )
            cv2.putText(
                img, name, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA
            )

    for det in detections:
        box = getattr(det, "bbox", None)
        if not box or len(box) != 4:
            continue
        x1, y1, x2, y2 = (int(round(float(v) * s)) for v, s in zip(box, (sx, sy, sx, sy)))
        name = str(getattr(det, "class_name", "vehicle"))
        cv2.rectangle(img, (x1, y1), (x2, y2), _BGR_COLORS.get(name, (37, 99, 235)), 2)
        cv2.putText(
            img,
            name,
            (x1, max(16, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
    cv2.putText(
        img, timecode, (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA
    )
    cv2.imwrite(str(target), img)


def _label_list(labels_dir: Path | None) -> list[Path]:
    """Labels in name order: label N belongs to video frame N.

    Video frame indices are sequential, while label names may carry source
    frame numbers. The explicit contract is positional, so an operator must
    supply a folder whose Nth file matches the Nth processed frame.
    """
    if labels_dir is None or not labels_dir.is_dir():
        return []
    return sorted(labels_dir.glob("*.txt"))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video", required=True, help="video file (.mp4/.avi) or RTSP URL")
    p.add_argument("--city", default="tier2_default")
    p.add_argument("--calibration", default=None, help="camera calibration JSON (optional)")
    p.add_argument(
        "--approaches",
        default=None,
        help="comma list of arm directions, e.g. north,north_east,south_east,south_west,north_west (default: north,south,east,west)",
    )
    p.add_argument(
        "--compatibility-groups",
        default=None,
        help="non-conflicting arm groups separated by ';', arms by ',' e.g. 'north;north_east,south_west' (default: engine opposite-pairing)",
    )
    p.add_argument("--max-frames", type=int, default=50)
    p.add_argument("--stride", type=int, default=1)
    p.add_argument("--detection-time", type=float, default=None)
    p.add_argument("--cycle-s", type=float, default=None)
    p.add_argument("--conf", type=float, default=None)
    p.add_argument(
        "--iou",
        type=float,
        default=0.6,
        help="box overlap limit for removing duplicates (0.45 was too strict in crowds)",
    )
    p.add_argument(
        "--registry",
        default=None,
        help="model registry folder (default: device.yaml tier)",
    )
    p.add_argument("--backend", default=None, help="detection backend (default: tier backend)")
    p.add_argument(
        "--gt-csv", default=None, help="hand counts (frame,count) for the shadow verdict"
    )
    p.add_argument(
        "--gt-labels-dir",
        default=None,
        help="YOLO label boxes for a detection recall check (explicit, never auto-detected)",
    )
    p.add_argument("--tiles", type=int, default=1, help="tile grid size; 1 = whole frame only")
    p.add_argument("--ensemble", default=None, help="second model registry to merge")
    p.add_argument(
        "--save-frames",
        type=int,
        default=0,
        help="also save every Nth annotated frame for the frame-details dialog",
    )
    p.add_argument("--out-dir", default=str(REPO / "output" / "video_test" / "run"))
    args = p.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_path = out_dir / "frames.jsonl"
    summary_path = out_dir / "summary.json"
    report_path = out_dir / "report.md"
    latest_path = out_dir / "latest.jpg"
    for path in (frames_path, summary_path, report_path, latest_path):
        path.unlink(missing_ok=True)

    profile = get_city_profile(args.city)
    tier, det_cfg = read_tier()
    chosen_registry = args.registry or det_cfg.get("registry_dir")
    registry_path = Path(chosen_registry)
    if not registry_path.is_absolute():
        registry_path = REPO / registry_path
    if not registry_path.is_dir():
        print(f"model registry not found: {registry_path}")
        return 1
    det_cfg["registry_dir"] = str(registry_path)
    if args.backend:
        det_cfg["backend"] = args.backend
    det_cfg["iou_threshold"] = args.iou
    if args.conf is not None:
        det_cfg["confidence_threshold"] = args.conf
    try:
        detector = DetectorPort.create(det_cfg, city_profile=profile)
        if args.ensemble:
            other_dir = Path(args.ensemble)
            if not other_dir.is_absolute():
                other_dir = REPO / other_dir
            other = DetectorPort.create(
                {**det_cfg, "registry_dir": str(other_dir)}, city_profile=profile
            )
            detector = EnsembleDetector(detector, other, args.iou)
        if args.tiles > 1:
            detector = TiledDetector(detector, args.tiles, args.iou)
    except (ImportError, ValueError, FileNotFoundError) as exc:
        print(f"detector unavailable: {exc}")
        return 1

    calibration = None
    if args.calibration:
        from adaptive_traffic.core.analytics.calibration import JunctionCalibration

        calibration = JunctionCalibration.from_json(args.calibration)

    from adaptive_traffic.core.simulation.engine import Direction

    known_dirs = {d.value for d in Direction}
    approaches = (
        [a.strip().lower() for a in args.approaches.split(",") if a.strip()]
        if args.approaches
        else ["north", "south", "east", "west"]
    )
    unknown_dirs = [a for a in approaches if a not in known_dirs]
    if unknown_dirs:
        print(f"unknown approach direction(s): {unknown_dirs}; known: {sorted(known_dirs)}")
        return 2
    groups = None
    if args.compatibility_groups:
        groups = [
            [a.strip().lower() for a in g.split(",") if a.strip()]
            for g in args.compatibility_groups.split(";")
            if g.strip()
        ]
        flat = [d for g in groups for d in g]
        if (
            not flat
            or any(not isinstance(g, list) or not g for g in groups)
            or sorted(flat) != sorted(approaches)
        ):
            print("--compatibility-groups must partition --approaches exactly (each arm once)")
            return 2
    cardinal = {"north", "south", "east", "west"}
    if set(approaches) - cardinal and calibration is None:
        # The uncalibrated fallback only knows the 4 cardinal picture buckets;
        # extra arms would be silently merged into them.
        print("non-cardinal approaches require --calibration (per-arm ROI polygons)")
        return 2
    if calibration is not None:
        cal_dirs = {a.direction for a in calibration.approaches}
        stray = cal_dirs - set(approaches)
        if stray:
            print(f"calibration directions not in --approaches (would be dropped): {sorted(stray)}")
            return 2
        uncovered = [a for a in approaches if a not in cal_dirs]
        if uncovered:
            print(f"warning: no calibration ROI for {uncovered}; those queues use picture-position fallback")

    recorder = _RecordingDetector(detector)
    pipe = StagedPipeline(recorder, QueueEstimator(profile, calibration=calibration))
    ix_config = {"approaches": approaches}
    if groups is not None:
        ix_config["compatibility_groups"] = groups
    sim, ix_id = create_loop(city_profile=profile, intersection_config=ix_config)
    headways = HeadwayTable.from_city_profile(profile)
    intersection = sim.intersections[ix_id]
    group_names = {
        i: "+".join(
            "".join(part[0] for part in d.value.split("_")).upper() for d in group
        )
        for i, group in enumerate(intersection.compatibility_groups)
    }
    stmp = create_ntcip_adapter(
        {"ntcip_controller_ip": "127.0.0.1", "ntcip_stmp_port": 5000},
        mock=True,
    )

    labels_dir = Path(args.gt_labels_dir) if args.gt_labels_dir else None
    if labels_dir is not None and not labels_dir.is_absolute():
        labels_dir = REPO / labels_dir
    label_list = _label_list(labels_dir)
    detection_totals = {"tp": 0, "fp": 0, "fn": 0, "gt": 0, "pred": 0, "frames": 0}

    rows: list[dict] = []
    class_totals: Counter[str] = Counter()
    with frames_path.open("w", encoding="utf-8") as handle:

        def collect(idx: int, frame: Any, outcome: dict) -> None:
            dets = recorder.last
            counts = Counter(str(getattr(d, "class_name", "vehicle")) for d in dets)
            class_totals.update(counts)
            label_path = label_list[idx] if idx < len(label_list) else None
            if label_path is not None:
                labelled = read_yolo_boxes(label_path, frame.shape)
                check = score_frame(pred_boxes(dets), labelled)
                for key, value in check.items():
                    if key in detection_totals:
                        detection_totals[key] += int(value)
                detection_totals["gt"] += len(labelled)
                detection_totals["pred"] += len(dets)
                detection_totals["frames"] += 1
            row = make_row(idx, outcome, counts)
            row["green_explanation"] = explain_green(counts, headways, 2.0)
            gate = getattr(sim, "actuation_gate", None)
            approved = getattr(gate, "approved", None) if gate else None
            row["approved_greens"] = (
                {str(p.phase_number - 1): float(p.green_time) for p in approved.phases}
                if approved is not None
                else {}
            )
            if args.save_frames and idx % args.save_frames == 0:
                name = f"frame_{idx}.jpg"
                _draw_frame(
                    frame,
                    dets,
                    f"frame {idx} | {profile.name}",
                    out_dir / name,
                    show_zones=calibration is None,
                )
                row["thumbnail"] = name
            rows.append(row)
            handle.write(json.dumps(row) + "\n")
            handle.flush()
            _draw_frame(
                frame,
                dets,
                f"frame {idx} | {profile.name}",
                latest_path,
                show_zones=calibration is None,
            )

        try:
            summary = run_video_stream(
                args.video,
                pipe,
                sim=sim,
                intersection_id=ix_id,
                stmp=stmp,
                max_frames=args.max_frames,
                stride=args.stride,
                detection_time_s=args.detection_time,
                cycle_s=args.cycle_s,
                on_frame=collect,
            )
        except (FileNotFoundError, RuntimeError) as exc:
            print(f"video source unavailable: {exc}")
            return 1

    verdict = build_verdict(rows, args.gt_csv, float(profile.signal_bounds.min_green))
    detection_check = None
    if detection_totals["frames"] and detection_totals["gt"]:
        detection_check = {
            **detection_totals,
            "recall": round(detection_totals["tp"] / detection_totals["gt"], 4),
            "precision": (
                round(detection_totals["tp"] / detection_totals["pred"], 4)
                if detection_totals["pred"]
                else 0.0
            ),
            "labels_dir": str(labels_dir.relative_to(REPO)) if labels_dir else "",
        }
    report = {
        "tier": tier,
        "city": args.city,
        "source": args.video,
        "calibrated": bool(calibration),
        "registry": str(registry_path.relative_to(REPO)),
        "iou_threshold": args.iou,
        "tiles": args.tiles,
        "class_colors": CLASS_COLORS,
        "group_names": group_names,
        "save_frames": args.save_frames,
        "approaches": approaches,
        "class_totals": dict(class_totals),
        "detection_check": detection_check,
        **summary.summary_dict(),
    }
    if verdict is not None:
        report["verdict"] = verdict["verdict"]
        report["shadow"] = verdict
    summary_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report_path.write_text(
        build_report(rows, report, args.city, args.video, verdict, detection_check),
        encoding="utf-8",
    )
    print(f"video test: {len(rows)} frames -> {out_dir}")
    print(f"verdict: {verdict['verdict'] if verdict else 'not checked'}")
    print(f"detection check: {detection_check['recall'] if detection_check else 'not checked'}")
    return 1 if int(report.get("failed_count", 0)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
