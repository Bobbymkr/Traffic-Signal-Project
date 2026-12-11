"""Contract tests for the playground layout."""

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "playground" / "shared"))

from canonical import CANONICAL_PATHS  # noqa: E402
from detection_score import MATCHER_VERSION  # noqa: E402


def test_manifest_lists_real_experiments():
    manifest = yaml.safe_load((ROOT / "playground" / "MANIFEST.yaml").read_text())
    assert manifest["version"] == 1
    assert manifest["experiments"]
    for entry in manifest["experiments"]:
        exp = ROOT / "playground" / entry["path"]
        assert (exp / "manifest.yaml").is_file()
        assert (exp / "results" / "decision.json").is_file()


def test_mirage_manifest_records_evidence():
    manifest = yaml.safe_load(
        (ROOT / "playground" / "experiments/mirage/manifest.yaml").read_text()
    )
    assert manifest["status"] == "rejected"
    assert manifest["matcher_version"] == MATCHER_VERSION
    assert manifest["raw"]["sha256"]
    assert manifest["promotion_pr"].startswith("https://")


def test_rejected_experiment_has_fail_decision():
    import json

    exp = ROOT / "playground" / "experiments" / "mirage"
    decision = json.loads((exp / "results" / "decision.json").read_text())
    assert decision["status"] == "FAIL"
    assert decision["pr"].startswith("https://")


def test_production_never_imports_playground():
    pattern = re.compile(r"^\s*(from|import)\s+playground\b", re.MULTILINE)
    for path in (ROOT / "src").rglob("*.py"):
        assert not pattern.search(path.read_text(encoding="utf-8")), path


def test_canonical_sources_are_named():
    assert "models/registry/india-yolov8n-final/metadata.json" in CANONICAL_PATHS
    assert "configs/device.yaml" in CANONICAL_PATHS
