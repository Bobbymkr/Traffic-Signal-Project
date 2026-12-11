"""Score model registries on labelled frames (detection recall + queue proxy).

Reads YOLO labels beside each frame. Outputs one row per configuration so the
choice of weights, IoU, tiling and ensemble is backed by the same 180 frames.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
PLAYGROUND = REPO / "playground" / "shared"
for path in (SRC, PLAYGROUND, Path(__file__).resolve().parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import cv2  # noqa: E402
from detection_score import pred_boxes, read_yolo_boxes, score_frame  # noqa: E402
from footage import err_stats  # noqa: E402
from score_candidates import score_candidate_jsonl  # noqa: E402

from adaptive_traffic.config.city_profile import get_city_profile  # noqa: E402
from adaptive_traffic.core.analytics.queue_estimator import QueueEstimator  # noqa: E402
from adaptive_traffic.core.detection.adapters_tiled import (  # noqa: E402
    EnsembleDetector,
    TiledDetector,
)
from adaptive_traffic.core.detection.base import DetectorPort  # noqa: E402


def build_detector(registry, conf, iou, tiles, ensemble, profile):
    cfg = {
        "backend": "onnx",
        "registry_dir": str(registry),
        "confidence_threshold": conf,
        "iou_threshold": iou,
    }
    detector = DetectorPort.create(cfg, city_profile=profile)
    if ensemble:
        other = DetectorPort.create(
            {**cfg, "registry_dir": str(ensemble)}, city_profile=profile
        )
        detector = EnsembleDetector(detector, other, iou)
    if tiles > 1:
        detector = TiledDetector(detector, tiles, iou)
    return detector


def score_one(detector, estimator, frames_dir, labels_dir, max_frames, iou):
    totals = {"tp": 0, "fp": 0, "fn": 0, "frames": 0, "gt": 0, "pred": 0}
    queues: list[int] = []
    truths: list[int] = []
    paths = sorted(frames_dir.glob("*.jpg"))
    if max_frames:
        paths = paths[:max_frames]
    for path in paths:
        frame = cv2.imread(str(path))
        if frame is None:
            continue
        detections = detector.detect(frame).detections or []
        labelled = read_yolo_boxes(labels_dir / f"{path.stem}.txt", frame.shape)
        frame_score = score_frame(pred_boxes(detections), labelled, iou)
        for key in ("tp", "fp", "fn"):
            totals[key] += int(frame_score[key])
        totals["frames"] += 1
        totals["gt"] += len(labelled)
        totals["pred"] += len(detections)
        queues.append(estimator.estimate_from_detections(detections).total_vehicles)
        truths.append(len(labelled))
    totals["recall"] = round(totals["tp"] / totals["gt"], 4) if totals["gt"] else 0.0
    totals["precision"] = round(totals["tp"] / totals["pred"], 4) if totals["pred"] else 0.0
    totals["queue_rmse"] = err_stats(queues, truths)["rmse"]
    return totals


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frames-dir", default="data/trafficcam/images/val")
    p.add_argument("--labels-dir", default="data/trafficcam/labels/val")
    p.add_argument(
        "--registries",
        nargs="+",
        default=[
            "models/registry/india-yolov8n-final",
            "models/registry/india-yolov8n-trafficcam",
        ],
    )
    p.add_argument("--ious", nargs="+", type=float, default=[0.45, 0.6])
    p.add_argument("--tiles", type=int, default=1)
    p.add_argument("--ensemble", default=None)
    p.add_argument("--candidate-jsonl", default=None, help="Mirage probe frames.jsonl")
    p.add_argument("--candidate-label", default="mirage")
    p.add_argument("--city", default="mumbai")
    p.add_argument("--conf", type=float, default=0.45)
    p.add_argument("--max-frames", type=int, default=0)
    p.add_argument("--out-json", default=None)
    args = p.parse_args()

    frames_dir = REPO / args.frames_dir
    labels_dir = REPO / args.labels_dir
    if not frames_dir.is_dir() or not labels_dir.is_dir():
        print(f"missing frames or labels dir: {frames_dir} / {labels_dir}")
        return 1

    profile = get_city_profile(args.city)
    estimator = QueueEstimator(profile)
    results = []
    if args.candidate_jsonl:
        candidate = REPO / args.candidate_jsonl
        for iou in args.ious:
            row = score_candidate_jsonl(
                candidate,
                frames_dir,
                labels_dir,
                args.max_frames,
                iou,
                args.candidate_label,
            )
            results.append(row)
            print(
                f"{row['registry']:42s} iou={iou:.2f} tp={row['tp']:4d} "
                f"recall={row['recall']:.3f} precision={row['precision']:.3f} "
                f"class_acc={row['class_accuracy']:.3f} extra={row['extra_objects']} "
                f"frames={row['frames']}"
            )
        if args.out_json:
            out = REPO / args.out_json
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(results, indent=2), encoding="utf-8")
            print(f"saved {out}")
        return 0

    for registry in args.registries:
        for iou in args.ious:
            det = build_detector(
                REPO / registry,
                args.conf,
                iou,
                args.tiles,
                REPO / args.ensemble if args.ensemble else None,
                profile,
            )
            row = {"registry": registry, "iou": iou, "tiles": args.tiles}
            row.update(score_one(det, estimator, frames_dir, labels_dir, args.max_frames, iou))
            results.append(row)
            print(
                f"{registry:42s} iou={iou:.2f} tiles={args.tiles} "
                f"tp={row['tp']:4d} recall={row['recall']:.3f} "
                f"precision={row['precision']:.3f} queue_rmse={row['queue_rmse']:.2f} "
                f"frames={row['frames']}"
            )
    if args.out_json:
        out = REPO / args.out_json
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"saved {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
