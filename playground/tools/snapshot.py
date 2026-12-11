"""Generate playground/system_snapshot.json from canonical sources."""

from __future__ import annotations

import ast
import hashlib
import json
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "playground" / "shared"))

from canonical import CANONICAL_PATHS  # noqa: E402


def _git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else ""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _literal_assign(source: str, name: str):
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            try:
                return ast.literal_eval(node.value)
            except (ValueError, TypeError):
                return None
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            try:
                return ast.literal_eval(node.value)
            except (ValueError, TypeError):
                return None
    return None


def _baseline_metrics(benchmarks: str) -> dict[str, float]:
    """Read the TrafficCAM IoU 0.6 row from BENCHMARKS.md."""
    match = re.search(
        r"^\|\s*TrafficCAM, IoU 0\.6\s*\|\s*\d+\s*\|\s*([0-9.]+)\s*\|\s*([0-9.]+)\s*\|",
        benchmarks,
        re.MULTILINE,
    )
    if not match:
        return {}
    return {"recall": float(match.group(1)), "precision": float(match.group(2))}


def build() -> dict:
    metadata = json.loads(
        (REPO / "models/registry/india-yolov8n-final/metadata.json").read_text(encoding="utf-8")
    )
    device = (REPO / "configs/device.yaml").read_text(encoding="utf-8")
    policies = (REPO / "src/adaptive_traffic/core/control/policies.py").read_text(encoding="utf-8")
    benchmarks = (REPO / "docs/BENCHMARKS.md").read_text(encoding="utf-8")
    profile = (REPO / "src/adaptive_traffic/config/city_profile.py").read_text(encoding="utf-8")
    dataset = (REPO / "docs/DATASET_SPEC.md").read_text(encoding="utf-8")

    tier_match = re.search(r"active_tier:\s*(\w+)", device)
    registry_match = re.search(r"registry_dir:\s*(\S+)", device)
    budget = _literal_assign(profile, "cycle_budget_s")

    source_sha = _git("log", "-1", "--format=%H", "--", *CANONICAL_PATHS)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "system_source_sha": source_sha,
        "python": platform.python_version(),
        "model": {
            "name": metadata.get("name"),
            "classes": metadata.get("classes", []),
            "mAP50": metadata.get("metrics", {}).get("mAP50_overall"),
            "per_class_mAP50": metadata.get("metrics", {}).get("per_class_mAP50", {}),
            "sha256": metadata.get("sha256_by_file", {}).get("model.onnx"),
        },
        "device_tier": {
            "active_tier": tier_match.group(1) if tier_match else "",
            "registry": registry_match.group(1) if registry_match else "",
        },
        "timing": {
            "default_headways": _literal_assign(policies, "DEFAULT_HEADWAYS") or {},
            "cycle_budget_s": budget if isinstance(budget, (int, float)) else 120.0,
        },
        "baseline_metrics": _baseline_metrics(benchmarks),
        "dataset_contract": {
            "classes": re.findall(r"^\s*\d+\s*\|\s*(\w+)\s*\|", dataset, re.MULTILINE)[:6],
            "source": "docs/DATASET_SPEC.md",
        },
        "shared_file_hashes": {
            "detection_score": _sha256(REPO / "playground/shared/detection_score.py"),
            "aliases": _sha256(REPO / "playground/shared/aliases.py"),
        },
    }


def main() -> int:
    snapshot = build()
    target = REPO / "playground" / "system_snapshot.json"
    target.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    print(f"snapshot written: {target.relative_to(REPO)} ({snapshot['system_source_sha'][:8]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
