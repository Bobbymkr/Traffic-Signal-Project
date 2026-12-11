"""Validate playground structure, result provenance and freshness."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PLAYGROUND = REPO / "playground"
sys.path.insert(0, str(PLAYGROUND / "shared"))

from canonical import CANONICAL_PATHS  # noqa: E402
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


def _git_source_sha() -> str:
    result = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", *CANONICAL_PATHS],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    problems: list[str] = []
    snapshot_path = PLAYGROUND / "system_snapshot.json"
    if not snapshot_path.is_file():
        print("FAIL: system_snapshot.json missing. Run: make playground-refresh")
        return 1
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    current_sha = _git_source_sha()
    if snapshot.get("system_source_sha") != current_sha:
        problems.append(
            f"snapshot source sha {str(snapshot.get('system_source_sha'))[:8]} "
            f"!= current {current_sha[:8]}; run make playground-refresh"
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
        freshness = "FRESH" if exp.get("baseline_snapshot") == current_sha else "STALE"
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
