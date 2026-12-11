"""Stage-0 Mirage probe: run Cactus Mirage on labelled frames, write rows.

No project engine internals are used. `describe()` supplies boxes and open
vocabulary names; `extract()` supplies one image-level bounded decision (it is
not a per-object classifier). Unknown names are flagged, never silently called
a car.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

# Open-vocabulary names -> the project's six-class contract.
VEHICLE_ALIASES: dict[str, str] = {
    "car": "car",
    "sedan": "car",
    "hatchback": "car",
    "suv": "car",
    "van": "car",
    "motorcycle": "two_wheeler",
    "motorbike": "two_wheeler",
    "moto": "two_wheeler",
    "bike": "two_wheeler",
    "two_wheeler": "two_wheeler",
    "scooter": "two_wheeler",
    "cyclist": "cycle",
    "taxi": "car",
    "race car": "car",
    "white car": "car",
    "yellow car": "car",
    "bus": "bus",
    "minibus": "bus",
    "mini_bus": "bus",
    "truck": "truck",
    "lcv": "truck",
    "tractor": "truck",
    "bicycle": "cycle",
    "cycle": "cycle",
    "auto": "autorickshaw",
    "autorickshaw": "autorickshaw",
    "auto rickshaw": "autorickshaw",
    "e_rickshaw": "autorickshaw",
    "e-rickshaw": "autorickshaw",
    "tempo": "autorickshaw",
}
SIX = {"car", "two_wheeler", "bus", "truck", "cycle", "autorickshaw"}

FORM = {
    "vehicle_class": {
        "enum": [
            "car",
            "two_wheeler",
            "bus",
            "truck",
            "bicycle",
            "auto",
            "tempo",
            "e_rickshaw",
            "pedestrian",
            "other",
        ]
    }
}


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 3)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frames-dir", default="data/trafficcam/images/val")
    p.add_argument("--max-frames", type=int, default=0)
    p.add_argument("--mode", choices=("describe", "extract", "both"), default="both")
    p.add_argument("--conf", type=float, default=0.0, help="minimum object score to keep")
    p.add_argument("--raw-first", type=int, default=10)
    p.add_argument("--out-dir", default="output/mirage")
    args = p.parse_args()

    frames_dir = REPO / args.frames_dir
    paths = sorted(frames_dir.glob("*.jpg"))
    if not paths:
        print(f"no frames in {frames_dir}")
        return 1
    if args.max_frames:
        paths = paths[: args.max_frames]

    out_dir = REPO / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_path = out_dir / "frames.jsonl"
    summary_path = out_dir / "summary.json"
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(exist_ok=True)

    os.environ.setdefault("CACTUS_TELEMETRY", "0")
    try:
        import cactus
    except ImportError as exc:
        print(f"cactus-compute unavailable: {exc}")
        return 1

    vision = cactus.Mirage()
    describe_ms: list[float] = []
    extract_ms: list[float] = []
    unknown_names: set[str] = set()
    frames_with_objects = 0
    total_objects = 0

    with rows_path.open("w", encoding="utf-8") as handle:
        for idx, path in enumerate(paths):
            row: dict[str, Any] = {"frame": idx, "source": str(path.relative_to(REPO))}
            if args.mode in ("describe", "both"):
                started = time.perf_counter()
                result = vision.describe(path, sections=["objects"], fields=["bbox", "score"])
                elapsed = (time.perf_counter() - started) * 1000
                describe_ms.append(elapsed)
                if idx < args.raw_first:
                    (raw_dir / f"frame_{idx}.json").write_text(
                        json.dumps(result, indent=2), encoding="utf-8"
                    )
                objects = []
                for obj in result.get("objects", []) or []:
                    name = str(obj.get("name", "unknown"))
                    score = float(obj.get("score", 0.0))
                    if score < args.conf:
                        continue
                    box = obj.get("bbox") or [0, 0, 0, 0]
                    key = VEHICLE_ALIASES.get(name.lower())
                    if key is None:
                        unknown_names.add(name)
                    objects.append(
                        {
                            "name": name,
                            "key": key,
                            "in_contract": key in SIX,
                            "score": score,
                            "bbox_1000": list(box),
                            "id": obj.get("id"),
                        }
                    )
                total_objects += len(objects)
                frames_with_objects += bool(objects)
                row["objects"] = objects
                row["describe_ms"] = round(elapsed, 3)
            if args.mode in ("extract", "both"):
                started = time.perf_counter()
                form = vision.extract(path, FORM)
                elapsed = (time.perf_counter() - started) * 1000
                extract_ms.append(elapsed)
                row["extract"] = form.get("form", {}).get("vehicle_class", {})
                row["extract_ms"] = round(elapsed, 3)
            handle.write(json.dumps(row) + "\n")
            handle.flush()
            if idx % 20 == 0:
                print(f"frame {idx}/{len(paths)}", flush=True)

    summary = {
        "mode": args.mode,
        "frames": len(paths),
        "total_objects": total_objects,
        "frames_with_objects": frames_with_objects,
        "describe_p50_ms": _percentile(describe_ms, 0.5),
        "describe_p95_ms": _percentile(describe_ms, 0.95),
        "extract_p50_ms": _percentile(extract_ms, 0.5),
        "extract_p95_ms": _percentile(extract_ms, 0.95),
        "unknown_names": sorted(unknown_names),
        "frames_path": str(rows_path.relative_to(REPO)),
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
