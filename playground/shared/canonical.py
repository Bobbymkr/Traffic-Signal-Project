"""Canonical sources that define the current system for the playground."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

CANONICAL_PATHS = [
    "models/registry/india-yolov8n-final/metadata.json",
    "configs/device.yaml",
    "configs/classes.yaml",
    "src/adaptive_traffic/core/control/policies.py",
    "docs/BENCHMARKS.md",
    "docs/DATASET_SPEC.md",
    "pyproject.toml",
]


def _normalized_bytes(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def canonical_file_hashes(repo: Path) -> dict[str, str]:
    """Hash canonical files by content, independent of checkout line endings."""
    hashes: dict[str, str] = {}
    for relative in CANONICAL_PATHS:
        path = repo / relative
        hashes[relative] = (
            hashlib.sha256(_normalized_bytes(path)).hexdigest() if path.is_file() else "missing"
        )
    return hashes


def fingerprint_hashes(hashes: dict[str, str]) -> str:
    payload = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def canonical_fingerprint(repo: Path) -> str:
    return fingerprint_hashes(canonical_file_hashes(repo))


def canonical_source_sha(repo: Path) -> str:
    """Best-effort provenance only. Never used for validation/freshness.

    GitHub PR checkouts are shallow merge commits, so a ``git log``-derived SHA
    there is not comparable with the branch SHA used when the snapshot was made.
    """
    result = subprocess.run(
        ["git", "log", "-1", "--no-merges", "--format=%H", "--", *CANONICAL_PATHS],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else ""
