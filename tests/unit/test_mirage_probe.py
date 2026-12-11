"""Mirage alias contract: vehicle synonyms map, unknown names stay flagged."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "playground" / "shared"))

from aliases import SIX, VEHICLE_ALIASES  # noqa: E402


def test_vehicle_synonyms_map_to_headway_keys():
    assert VEHICLE_ALIASES["cyclist"] == "cycle"
    assert VEHICLE_ALIASES["taxi"] == "car"
    assert VEHICLE_ALIASES["race car"] == "car"
    assert VEHICLE_ALIASES["e_rickshaw"] == "autorickshaw"
    assert VEHICLE_ALIASES["tempo"] == "autorickshaw"


def test_scene_clutter_is_not_silently_a_car():
    for name in ("tree", "fence", "road", "street light", "watermark"):
        assert VEHICLE_ALIASES.get(name.lower()) not in SIX
