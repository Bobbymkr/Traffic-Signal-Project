"""Run the adaptive traffic closed loop on a recorded video or RTSP stream.

Example:
  .venv\\Scripts\\python.exe scripts/run_video_loop.py --video path/to/clip.mp4 --city mumbai
  .venv\\Scripts\\python.exe scripts/run_video_loop.py --rtsp rtsp://user:pass@ip/stream \\
    --max-frames 30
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

from adaptive_traffic.adapters import create_ntcip_adapter  # noqa: E402
from adaptive_traffic.config.city_profile import get_city_profile  # noqa: E402
from adaptive_traffic.config.device_tier import read_tier  # noqa: E402
from adaptive_traffic.core.analytics.calibration import JunctionCalibration  # noqa: E402
from adaptive_traffic.core.analytics.queue_estimator import QueueEstimator  # noqa: E402
from adaptive_traffic.core.closed_loop import create_loop  # noqa: E402
from adaptive_traffic.core.detection.base import DetectorPort  # noqa: E402
from adaptive_traffic.core.pipeline import StagedPipeline  # noqa: E402
from adaptive_traffic.core.video_runner import run_video_stream  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--video", help="Path to recorded video file (.mp4/.avi)")
    src_group.add_argument("--rtsp", help="RTSP camera URL")
    parser.add_argument("--city", default="tier2_default", help="City profile name")
    parser.add_argument("--max-frames", type=int, default=50, help="Max sampled frames")
    parser.add_argument("--stride", type=int, default=1, help="Process every Nth frame")
    parser.add_argument(
        "--detection-time",
        type=float,
        default=None,
        help="Optional phase-end sampling window in seconds (e.g. 5.0)",
    )
    parser.add_argument(
        "--cycle-s",
        type=float,
        default=None,
        help="Cycle length in seconds used with --detection-time",
    )
    parser.add_argument("--ntcip-ip", default="127.0.0.1")
    parser.add_argument("--ntcip-port", type=int, default=5000)
    parser.add_argument(
        "--live-ntcip",
        action="store_true",
        help="Send live UDP STMP packets instead of mock adapter",
    )
    parser.add_argument("--out-json", default=None, help="Optional JSON summary output path")
    parser.add_argument(
        "--calibration",
        default=None,
        help="Optional JunctionCalibration JSON path for per-lane ROI/homography",
    )
    args = parser.parse_args()

    source = args.video if args.video is not None else args.rtsp
    tier, det_cfg = read_tier()
    reg = det_cfg.get("registry_dir")
    if reg and not Path(reg).is_absolute():
        det_cfg["registry_dir"] = str(REPO / reg)

    profile = get_city_profile(args.city)
    cal = JunctionCalibration.from_json(args.calibration) if args.calibration else None
    detector = DetectorPort.create(det_cfg, city_profile=profile)
    estimator = QueueEstimator(profile, calibration=cal)
    pipeline = StagedPipeline(detector, estimator)
    sim, ix_id = create_loop(city_profile=profile)
    stmp = create_ntcip_adapter(
        {"ntcip_controller_ip": args.ntcip_ip, "ntcip_stmp_port": args.ntcip_port},
        mock=not args.live_ntcip,
    )

    summary = run_video_stream(
        source,
        pipeline,
        sim=sim,
        intersection_id=ix_id,
        stmp=stmp,
        max_frames=args.max_frames,
        stride=args.stride,
        detection_time_s=args.detection_time,
        cycle_s=args.cycle_s,
    )
    report = {"tier": tier, "city": args.city, **summary.summary_dict()}
    print(json.dumps(report, indent=2))
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
