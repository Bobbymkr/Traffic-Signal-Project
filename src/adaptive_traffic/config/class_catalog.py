"""Load the single vehicle-class catalog from configs/classes.yaml.

Stdlib-only fallback keeps core importable without PyYAML; a validation test
asserts the YAML and this fallback agree, so drift fails CI instead of silently
changing a discharge rate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
CATALOG_PATH = REPO / "configs" / "classes.yaml"

FALLBACK: dict[str, Any] = {
    "version": 1,
    "model_classes": ["car", "motorcycle", "bus", "truck", "bicycle", "auto"],
    "headways": {
        "two_wheeler": 1.0,
        "car": 2.0,
        "autorickshaw": 2.0,
        "cycle": 1.0,
        "tractor": 2.5,
        "bus": 3.2,
        "truck": 3.2,
        "bus_pedigree": 3.2,
    },
    "aliases": {
        "car": "car",
        "motorcycle": "two_wheeler",
        "moto": "two_wheeler",
        "two_wheeler": "two_wheeler",
        "bus": "bus",
        "truck": "truck",
        "bicycle": "cycle",
        "cycle": "cycle",
        "auto": "autorickshaw",
        "autorickshaw": "autorickshaw",
        "three-wheeler": "autorickshaw",
        "tractor": "tractor",
        "bus_pedigree": "bus_pedigree",
        "van": "car",
        "lcv": "truck",
        "muv": "car",
        "suv": "car",
        "sedan": "car",
        "hatchback": "car",
    },
    "colors": {
        "car": "#2563eb",
        "two_wheeler": "#10b981",
        "autorickshaw": "#f59e0b",
        "bus": "#7c3aed",
        "truck": "#dc2626",
        "cycle": "#0ea5e9",
    },
}


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    """Return the class catalog; fall back to the verified literals on error."""

    def _copy(value: Any) -> Any:
        if isinstance(value, dict):
            return dict(value)
        if isinstance(value, list):
            return list(value)
        return value

    try:
        import yaml

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, ImportError):
        return {key: _copy(value) for key, value in FALLBACK.items()}

    catalog = {key: _copy(value) for key, value in FALLBACK.items()}
    for key in ("model_classes", "headways", "aliases", "colors"):
        if key in raw and raw[key]:
            catalog[key] = raw[key] if key == "model_classes" else dict(raw[key])
    return catalog
