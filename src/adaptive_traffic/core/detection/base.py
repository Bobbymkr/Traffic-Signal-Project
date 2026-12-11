"""
Detector Port
Backend-agnostic vehicle detection contract
"""

import importlib
import re
import warnings
from abc import ABC, abstractmethod
from typing import Optional

import numpy as np

from adaptive_traffic.config.city_profile import CityProfile
from adaptive_traffic.core.domain import DetectionResult

_BACKEND_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


class DetectorPort(ABC):
    """Port for pluggable detection backends"""

    @abstractmethod
    def detect(self, frame: np.ndarray) -> DetectionResult:
        """Detect vehicles in a single frame"""
        pass

    @classmethod
    def create(cls, config: dict, city_profile: Optional[CityProfile] = None) -> "DetectorPort":
        """Create a detector by backend name from device-tier config.

        A new backend needs an adapter module exposing ``create_detector`` and
        a ``backend:`` value in configs/device.yaml — no edit to this factory.
        """
        backend = str(config.get("backend", config.get("detection_backend", "ultralytics")))
        if not _BACKEND_NAME.fullmatch(backend):
            raise ValueError(f"Invalid detection backend name: {backend!r}")
        module_name = f"adaptive_traffic.core.detection.adapters_{backend}"
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError as exc:
            if exc.name == module_name:
                raise ValueError(f"Unknown detection backend: {backend}") from None
            raise
        factory = getattr(module, "create_detector", None)
        if factory is None:
            raise ValueError(f"Adapter {module_name} has no create_detector()")
        try:
            return factory(config, city_profile)
        except RuntimeError as exc:
            if backend == "tensorrt":
                warnings.warn(f"{exc} falling back to onnx.", RuntimeWarning, stacklevel=2)
                return cls.create({**config, "backend": "onnx", "prefer_int8": False}, city_profile)
            raise
