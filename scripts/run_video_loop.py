"""Run the adaptive traffic closed loop on a recorded video or RTSP stream.

Example:
  .venv\\Scripts\\python.exe scripts/run_video_loop.py --video path/to/clip.mp4 --city mumbai
  .venv\\Scripts\\python.exe scripts/run_video_loop.py --rtsp rtsp://user:pass@ip/stream \\
    --max-frames 30
"""

from __future__ import annotations

import argparse
import hashlib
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
from adaptive_traffic.config.settings import get_settings, validate_production_profile  # noqa: E402
from adaptive_traffic.core.analytics.calibration import JunctionCalibration  # noqa: E402
from adaptive_traffic.core.analytics.queue_estimator import QueueEstimator  # noqa: E402
from adaptive_traffic.core.authority import (  # noqa: E402
    AuthorityRegistry,
    lease_identity_trusted,
    load_lease,
    verify_cosign_bundle,
)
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
        "--lease",
        default=None,
        help="Operator authority lease JSON (required with --live-ntcip)",
    )
    parser.add_argument(
        "--calibration",
        default=None,
        help="Optional JunctionCalibration JSON path for per-lane ROI/homography",
    )
    args = parser.parse_args()

    if args.live_ntcip and not args.calibration:
        print("ERROR: field mode (--live-ntcip) requires --calibration for the camera.")
        return 1
    if args.live_ntcip and not args.lease:
        print("ERROR: field mode (--live-ntcip) requires an operator --lease.")
        return 1

    authority = None
    if args.lease:
        lease, err = load_lease(args.lease)
        if err:
            print(f"ERROR: {err}")
            return 1
        if not lease.shadow_report or not Path(lease.shadow_report).is_file():
            print("ERROR: lease must reference an existing shadow report JSON.")
            return 1
        runtime_settings = get_settings()
        if runtime_settings.environment == "production":
            problems = validate_production_profile(runtime_settings)
            if problems:
                print("ERROR: unsafe production profile: " + "; ".join(problems))
                return 1
            trusted_ok, trusted_detail = lease_identity_trusted(
                lease,
                runtime_settings.trusted_cosign_identities,
                runtime_settings.cosign_oidc_issuer,
            )
            if not trusted_ok:
                print(f"ERROR: lease trust refused: {trusted_detail}")
                return 1
        report_path = Path(lease.shadow_report)
        report_bytes = report_path.read_bytes()
        if lease.shadow_sha256 and hashlib.sha256(report_bytes).hexdigest() != lease.shadow_sha256:
            print("ERROR: shadow report hash does not match the lease; lease refused.")
            return 1
        if lease.shadow_bundle:
            bundle = Path(lease.shadow_bundle)
            if not bundle.is_file():
                print("ERROR: lease shadow_bundle file is missing.")
                return 1
            ok, detail = verify_cosign_bundle(
                report_path,
                bundle,
                lease.expected_identity,
                lease.expected_oidc_issuer,
            )
            if not ok:
                print(f"ERROR: shadow report signature refused: {detail}")
                return 1
        elif get_settings().environment == "production":
            print("ERROR: production leases require a cosign shadow_bundle.")
            return 1
        report = json.loads(report_bytes)
        if report.get("verdict") != "DEPLOY_CANDIDATE":
            print("ERROR: shadow report is not DEPLOY_CANDIDATE; lease refused.")
            return 1
        authority = AuthorityRegistry()
        reason = authority.activate(lease)
        if reason != "ok":
            print(f"ERROR: lease refused: {reason}")
            return 1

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
    s = get_settings()
    stmp = create_ntcip_adapter(
        {
            "ntcip_controller_ip": args.ntcip_ip,
            "ntcip_stmp_port": args.ntcip_port,
            "ntcip_snmp_version": s.ntcip_snmp_version,
            "ntcip_snmp_user": s.ntcip_snmp_user,
            "ntcip_snmp_auth_key": s.ntcip_snmp_auth_key,
            "ntcip_snmp_priv_key": s.ntcip_snmp_priv_key,
            "ntcip_snmp_auth_protocol": s.ntcip_snmp_auth_protocol,
            "ntcip_snmp_priv_protocol": s.ntcip_snmp_priv_protocol,
        },
        mock=not args.live_ntcip,
    )
    # Field mode attaches the SNMP loop detectors as presence authority.
    sim, ix_id = create_loop(
        city_profile=profile,
        detector=stmp if args.live_ntcip else None,
        authority=authority,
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
