"""Shadow mode: run the full loop, never write the controller, and gate promotion.

 collects recommended-vs-actual timing frame by frame, then applies the
 Phase-3 verdict (non-blind detector, hand-count queue RMSE <= 0.5, no starved
 approach). Ground truth is the hand-count CSV from TESTING_DOCUMENTATION.md.

   python scripts/run_shadow.py --frames-dir footage/<run>/frames \
       --gt-csv footage/<run>/ground_truth.csv --out-json evals/results/shadow.json
   python scripts/run_shadow.py --video clip.mp4 --max-frames 50
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from footage import load_frames, read_gt_csv  # noqa: E402

from adaptive_traffic.adapters import create_ntcip_adapter  # noqa: E402
from adaptive_traffic.config.city_profile import get_city_profile  # noqa: E402
from adaptive_traffic.config.device_tier import read_tier  # noqa: E402
from adaptive_traffic.core.analytics.calibration import JunctionCalibration  # noqa: E402
from adaptive_traffic.core.analytics.queue_estimator import QueueEstimator  # noqa: E402
from adaptive_traffic.core.closed_loop import create_loop, run_frame  # noqa: E402
from adaptive_traffic.core.detection.base import DetectorPort  # noqa: E402
from adaptive_traffic.core.pipeline import StagedPipeline  # noqa: E402
from adaptive_traffic.core.shadow import summarize  # noqa: E402
from adaptive_traffic.core.video_runner import run_video_stream  # noqa: E402


def _row(idx: int, name: str | int, outcome: dict) -> dict:
    return {
        "frame": name,
        "detected": outcome["detected"],
        "queued": outcome["queued"],
        "sensing": outcome["sensing"],
        "would_hold_reason": outcome["would_hold_reason"],
        "roi_miss_ratio": outcome.get("roi_miss_ratio", 0.0),
        "phase": outcome["phase"],
        "demands": outcome["demands"],
        "greens": outcome["greens"],
        "recommended": outcome["recommended"],
        "actual": outcome["actual"],
        "stage_ms": outcome["stage_ms"],
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", help="recorded clip (.mp4/.avi)")
    source.add_argument("--rtsp", help="RTSP stream URL")
    source.add_argument("--frames-dir", help="directory of extracted frames")
    p.add_argument("--city", default="tier2_default")
    p.add_argument("--calibration", default=None, help="JunctionCalibration JSON for the camera")
    p.add_argument("--gt-csv", default=None, help="hand-count CSV (frame,count header)")
    p.add_argument("--conf", type=float, default=None, help="override detection confidence")
    p.add_argument("--max-frames", type=int, default=0)
    p.add_argument("--stride", type=int, default=1)
    p.add_argument("--detection-time", type=float, default=None)
    p.add_argument("--cycle-s", type=float, default=None)
    p.add_argument("--ntcip-ip", default=None, help="read actual timing from a real controller")
    p.add_argument("--ntcip-port", type=int, default=5000)
    p.add_argument("--out-jsonl", default=None, help="per-frame outcome log")
    p.add_argument("--out-json", default=None, help="verdict summary JSON")
    args = p.parse_args()

    if args.ntcip_ip and not args.calibration:
        print("ERROR: field shadow mode (--ntcip-ip) requires --calibration for the camera.")
        return 1

    tier, det_cfg = read_tier()
    reg = det_cfg.get("registry_dir")
    if reg and not Path(reg).is_absolute():
        det_cfg["registry_dir"] = str(REPO / reg)
    if args.conf is not None:
        det_cfg["confidence_threshold"] = args.conf

    profile = get_city_profile(args.city)
    cal = JunctionCalibration.from_json(args.calibration) if args.calibration else None
    try:
        detector = DetectorPort.create(det_cfg, city_profile=profile)
    except (ImportError, ValueError, FileNotFoundError) as exc:
        print(f"detector unavailable: {exc}")
        return 1
    estimator = QueueEstimator(profile, calibration=cal)
    pipe = StagedPipeline(detector, estimator)

    stmp = create_ntcip_adapter(
        {
            "ntcip_controller_ip": args.ntcip_ip or "127.0.0.1",
            "ntcip_stmp_port": args.ntcip_port,
        },
        mock=args.ntcip_ip is None,
    )
    sim, ix_id = create_loop(
        city_profile=profile,
        detector=stmp if args.ntcip_ip else None,
    )

    rows: list[dict] = []
    names: list[str] = []
    if args.frames_dir:
        frames, names, skipped = load_frames(args.frames_dir, args.max_frames)
        if not frames:
            print(f"no readable frames in {args.frames_dir}")
            return 1
        if skipped:
            print(f"warning: skipped {skipped} unreadable files")
        for idx, (frame, name) in enumerate(zip(frames, names)):
            if idx % args.stride:
                continue
            outcome = run_frame(pipe, sim, ix_id, stmp, frame, shadow=True)
            rows.append(_row(idx, Path(name).stem, outcome))
    else:
        source_url = args.video or args.rtsp
        max_frames = args.max_frames or None

        def collect(idx: int, _frame: object, outcome: dict) -> None:
            rows.append(_row(idx, idx, outcome))

        try:
            run_video_stream(
                source_url,
                pipe,
                sim=sim,
                intersection_id=ix_id,
                stmp=stmp,
                max_frames=max_frames,
                stride=args.stride,
                detection_time_s=args.detection_time,
                cycle_s=args.cycle_s,
                on_frame=collect,
                shadow=True,
            )
        except (FileNotFoundError, RuntimeError) as exc:
            print(f"video source unavailable: {exc}")
            return 1

    gt = None
    if args.gt_csv:
        gt_map = read_gt_csv(args.gt_csv)
        gt = [gt_map.get(str(r["frame"]), 0) for r in rows]

    verdict = summarize(rows, gt, min_green_s=float(profile.signal_bounds.min_green))
    report = {"tier": tier, "city": args.city, "source": args.frames_dir or args.video or args.rtsp,
              **verdict}

    if args.out_jsonl:
        Path(args.out_jsonl).write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
        )
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(
        f"shadow frames={verdict['frames']} det_total={verdict['det_total']} "
        f"blind={verdict['blind']} queue_rmse={verdict['queue_rmse']} "
        f"would_have_held={verdict['would_have_held']} "
        f"starvation={verdict['starvation_violations']} verdict={verdict['verdict']}"
    )
    if verdict["reasons"]:
        print("reasons: " + ", ".join(verdict["reasons"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
