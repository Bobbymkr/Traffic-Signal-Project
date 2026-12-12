"""City -> footage selection for the one-command demo (scripts/demo_sgp.py).

Pure helper only: fake filenames on tmp_path, no model, no camera.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from demo_sgp import CITY_FOOTAGE, FOOTAGE_LABEL, pick_for_city  # noqa: E402


def _make(tmp_path, names):
    d = tmp_path / "frames"
    d.mkdir()
    paths = []
    for name in names:
        p = d / name
        p.write_text("x")
        paths.append(p)
    return paths


MIXED = [
    "BLR_1_frame0.jpg",
    "Mumbai_1_frame0.jpg",
    "Mumbai_2_frame0.jpg",
    "Noida_1_frame0.jpg",
    "NITK4_1_frame0.jpg",
]


def test_mumbai_picks_only_mumbai(tmp_path):
    picked, tag = pick_for_city(_make(tmp_path, MIXED), "mumbai", 8)
    assert tag == "Mumbai"
    assert picked and all(p.name.startswith("Mumbai_") for p in picked)


def test_bangalore_picks_only_blr(tmp_path):
    picked, tag = pick_for_city(_make(tmp_path, MIXED), "bangalore", 8)
    assert tag == "BLR"
    assert picked and all(p.name.startswith("BLR_") for p in picked)


def test_delhi_and_tier2_use_labelled_proxies(tmp_path):
    paths = _make(tmp_path, MIXED)
    picked, tag = pick_for_city(paths, "delhi", 8)
    assert tag == "Noida" and all(p.name.startswith("Noida_") for p in picked)
    picked, tag = pick_for_city(paths, "tier2_default", 8)
    assert tag == "NITK4" and all(p.name.startswith("NITK4_") for p in picked)


def test_city_without_footage_falls_back_and_says_none(tmp_path):
    picked, tag = pick_for_city(_make(tmp_path, MIXED), "surat", 8)
    assert tag == "none"
    assert len(picked) == len(MIXED)  # full pool, not an empty result


def test_unknown_city_does_not_crash(tmp_path):
    picked, tag = pick_for_city(_make(tmp_path, MIXED), "atlantis", 8)
    assert tag == "none" and len(picked) == len(MIXED)


def test_frame_limit_and_short_pool(tmp_path):
    paths = _make(tmp_path, [f"Mumbai_{i}_frame0.jpg" for i in range(5)])
    picked, tag = pick_for_city(paths, "mumbai", 2)
    assert tag == "Mumbai" and len(picked) == 2
    picked, _ = pick_for_city(paths, "mumbai", 50)
    assert len(picked) == 5  # never invents frames


def test_every_city_tag_has_a_human_label():
    for tag in CITY_FOOTAGE.values():
        assert tag in FOOTAGE_LABEL
