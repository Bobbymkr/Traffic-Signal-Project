"""Phase-0 glass-informed theme: backdrop mesh, tinted pill primary, plain truth chips."""

import sys
import tomllib
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from adaptive_traffic.ui.theme import BASE_CSS, PAGE_BG, card, chip  # noqa: E402


def test_backdrop_mesh_over_base_colour():
    assert "radial-gradient" in BASE_CSS
    assert PAGE_BG in BASE_CSS


def test_config_background_matches_page_bg():
    cfg = tomllib.loads((SRC.parent / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["theme"]["backgroundColor"] == PAGE_BG


def test_primary_button_is_tinted_pill_40px():
    assert "stBaseButton-primary" in BASE_CSS
    assert "border-radius:999px" in BASE_CSS
    assert "min-height:2.5rem" in BASE_CSS


def test_numbers_tabular_and_panels_rounded_16():
    assert "tabular-nums" in BASE_CSS
    assert "border-radius:16px" in card("T", "1", tone="#2563eb")


def test_no_deprecated_use_container_width():
    roots = [SRC / "adaptive_traffic" / "ui", SRC / "ui"]
    offenders = [
        str(p)
        for root in roots
        for p in root.rglob("*.py")
        if "use_container_width" in p.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_truth_chip_stays_plain_static():
    # Vendor law: status text must be readable at a glance, never flowing glass (GlassBadge).
    html = chip("MEASURED")
    assert "MEASURED" in html
    assert "animat" not in html and "flow" not in html
