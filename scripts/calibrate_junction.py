"""Generate and verify a 4-point homography + ROI junction calibration JSON.

Example:
  .venv\\Scripts\\python.exe scripts/calibrate_junction.py \\
    --camera-id surat_cam_1 --direction north --lane 0 \\
    --width 1280 --height 720 \\
    --points 420,680 860,680 740,260 540,260 \\
    --road-width-m 7.0 --road-length-m 35.0 \\
    --out configs/calibration_example.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from adaptive_traffic.core.analytics.calibration import (  # noqa: E402
    ApproachCalibration,
    JunctionCalibration,
    compute_homography,
    project_point_meters,
)


def _parse_point(text: str) -> tuple[float, float]:
    xs, ys = text.split(",", 1)
    return float(xs), float(ys)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera-id", required=True)
    parser.add_argument("--direction", default="north")
    parser.add_argument("--lane", type=int, default=0)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument(
        "--points",
        nargs=4,
        required=True,
        help="Four x,y pixel corners: stop-left stop-right upstream-right upstream-left",
    )
    parser.add_argument("--road-width-m", type=float, default=7.0)
    parser.add_argument("--road-length-m", type=float, default=35.0)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--append",
        action="store_true",
        help="append this approach to an existing --out calibration (multi-arm junctions)",
    )
    args = parser.parse_args()

    src_px = [_parse_point(p) for p in args.points]
    dst_m = [
        (0.0, 0.0),
        (args.road_width_m, 0.0),
        (args.road_width_m, args.road_length_m),
        (0.0, args.road_length_m),
    ]
    H = compute_homography(src_px, dst_m)
    approach = ApproachCalibration(
        direction=args.direction,
        lane_idx=args.lane,
        roi_polygon=src_px,
        homography=H,
    )
    if args.append and Path(args.out).exists():
        cal = JunctionCalibration.from_json(args.out)
        if (cal.camera_id, cal.image_width_px, cal.image_height_px) != (
            args.camera_id,
            args.width,
            args.height,
        ):
            parser.error("--append: camera_id/width/height must match the existing calibration")
        cal.approaches.append(approach)
    else:
        cal = JunctionCalibration(
            camera_id=args.camera_id,
            image_width_px=args.width,
            image_height_px=args.height,
            approaches=[approach],
        )
    cal.to_json(args.out)
    mid_px = ((src_px[0][0] + src_px[2][0]) / 2.0, (src_px[0][1] + src_px[2][1]) / 2.0)
    print(f"Saved {args.out}; midpoint {mid_px} -> {project_point_meters(H, mid_px)} m")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
