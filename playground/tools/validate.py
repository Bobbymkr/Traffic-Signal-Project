"""Validate playground structure, result provenance and freshness."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PLAYGROUND = REPO / "playground"
sys.path.insert(0, str(PLAYGROUND / "shared"))

from canonical import canonical_fingerprint  # noqa: E402
from detection_score import MATCHER_VERSION  # noqa: E402

REQUIRED = [
    "id",
    "title",
    "status",
    "baseline_snapshot",
    "dataset_id",
    "matcher_version",
    "result_files",
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    problems: list[str] = []
    snapshot_path = PLAYGROUND / "system_snapshot.json"
    if not snapshot_path.is_file():
        print("FAIL: system_snapshot.json missing. Run: make playground-refresh")
        return 1
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    current_fingerprint = canonical_fingerprint(REPO)
    if not snapshot.get("source_fingerprint"):
        problems.append("snapshot has no source_fingerprint; run make playground-refresh")
    elif snapshot["source_fingerprint"] != current_fingerprint:
        problems.append(
            f"snapshot fingerprint {snapshot['source_fingerprint'][:8]} "
            f"!= current canonical content {current_fingerprint[:8]}; "
            "run make playground-refresh"
        )

    manifest = yaml.safe_load((PLAYGROUND / "MANIFEST.yaml").read_text(encoding="utf-8"))
    entries = manifest.get("experiments", []) if manifest else []
    if not entries:
        problems.append("MANIFEST.yaml has no experiments")

    for entry in entries:
        exp_dir = PLAYGROUND / entry["path"]
        manifest_path = exp_dir / "manifest.yaml"
        if not manifest_path.is_file():
            problems.append(f"missing {entry['path']}/manifest.yaml")
            continue
        exp = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        for key in REQUIRED:
            if key not in exp:
                problems.append(f"{entry['path']}: missing manifest key {key}")
        if exp.get("matcher_version") != MATCHER_VERSION:
            problems.append(f"{entry['path']}: matcher version differs from shared matcher")
        baseline_fingerprint = exp.get("baseline_fingerprint")
        if baseline_fingerprint:
            freshness = "FRESH" if baseline_fingerprint == current_fingerprint else "STALE"
        elif exp.get("baseline_snapshot") == snapshot.get("system_source_sha"):
            freshness = "FRESH"
        else:
            freshness = "UNKNOWN"
        decision_path = exp_dir / "results" / "decision.json"
        for name, rel in (exp.get("result_files") or {}).items():
            path = exp_dir / rel
            if not path.is_file():
                problems.append(f"{entry['path']}: missing result {name} ({rel})")
            else:
                try:
                    json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    problems.append(f"{entry['path']}: invalid JSON in {rel}")
        if decision_path.is_file():
            decision = json.loads(decision_path.read_text(encoding="utf-8"))
            status, verdict = exp.get("status"), decision.get("status")
            if status == "promoted" and verdict != "PASS":
                problems.append(f"{entry['path']}: promoted but decision is {verdict}")
            if status == "rejected" and verdict != "FAIL":
                problems.append(f"{entry['path']}: rejected but decision is {verdict}")
        raw = exp.get("raw") or {}
        raw_rel = raw.get("frames_jsonl")
        if raw_rel:
            raw_path = exp_dir / raw_rel
            if raw_path.is_file() and raw.get("sha256"):
                if _sha256(raw_path) != raw["sha256"]:
                    problems.append(f"{entry['path']}: raw result hash mismatch")
        print(f"{entry['path']}: status={exp.get('status')} freshness={freshness}")

    for py in (REPO / "src").rglob("*.py"):
        text = py.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*(from|import)\s+playground\b", text, re.MULTILINE):
            problems.append(f"production code imports playground: {py.relative_to(REPO)}")

    if problems:
        print("PLAYGROUND CHECK FAILED")
        for problem in problems:
            print(f" - {problem}")
        return 1
    print("PLAYGROUND CHECK OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
