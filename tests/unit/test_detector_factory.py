"""Backend factory is config-driven and closed to arbitrary imports."""

import sys
import types
from pathlib import Path

import pytest

from adaptive_traffic.core.detection.base import DetectorPort

ADAPTERS = Path(__file__).resolve().parents[2] / "src/adaptive_traffic/core/detection"


def test_every_adapter_exposes_create_detector():
    for name in ("onnx", "tensorrt", "ultralytics"):
        source = (ADAPTERS / f"adapters_{name}.py").read_text(encoding="utf-8")
        assert "def create_detector(" in source, name


def test_generic_loader_calls_adapter_factory():
    name = "adaptive_traffic.core.detection.adapters_probe"
    fake = types.ModuleType(name)
    fake.create_detector = lambda config, profile: (config.get("marker"), profile)
    sys.modules[name] = fake
    try:
        assert DetectorPort.create({"backend": "probe", "marker": 7}, "profile") == (7, "profile")
    finally:
        del sys.modules[name]


def test_factory_rejects_path_like_names():
    with pytest.raises(ValueError, match="Invalid detection backend"):
        DetectorPort.create({"backend": "../evil"})


def test_factory_rejects_unknown_backend():
    with pytest.raises(ValueError, match="Unknown detection backend"):
        DetectorPort.create({"backend": "not_a_real_backend"})
