"""The class catalog is the single source for names, headways and colours."""

import json
from pathlib import Path

import yaml

from adaptive_traffic.config.class_catalog import CATALOG_PATH, load_catalog

ROOT = Path(__file__).resolve().parents[2]


def test_catalog_maps_every_model_class_to_a_headway_and_colour():
    catalog = load_catalog()
    for name in catalog["model_classes"]:
        key = catalog["aliases"][name]
        assert key in catalog["headways"], name
        assert key in catalog["colors"], name


def test_catalog_agrees_with_model_metadata():
    metadata = json.loads(
        (ROOT / "models/registry/india-yolov8n-final/metadata.json").read_text(encoding="utf-8")
    )
    catalog = load_catalog()
    assert set(metadata["classes"]) == set(catalog["model_classes"])


def test_catalog_file_and_fallback_are_the_same_shape():
    raw = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    catalog = load_catalog()
    for section in ("model_classes", "headways", "aliases", "colors"):
        assert set(raw[section]) == set(catalog[section])
