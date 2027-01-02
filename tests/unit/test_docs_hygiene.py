"""Documentation hygiene: relative links resolve; README numbers stay pinned.

The pins below are the canonical gate counts (see AGENTS.md). When the suite
size changes legitimately, update them here and in README.md together.
"""

import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LINK_FILES = ["README.md", "docs/README.md", "docs/FILM.md", "llms.txt"]
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

# Canonical pins: detector mAP50 (BENCHMARKS.md) and gate counts (AGENTS.md).
README_PINS = ["0.8477", "297 passed", "304 passed"]


def _broken_relative_links(path: Path) -> list[str]:
    broken = []
    for url in LINK_RE.findall(path.read_text(encoding="utf-8")):
        url = url.strip()
        if url.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = urllib.parse.unquote(url.split("#")[0])
        if target and not (path.parent / target).resolve().exists():
            broken.append(url)
    return broken


def test_entry_doc_relative_links_resolve() -> None:
    for rel in LINK_FILES:
        assert not _broken_relative_links(ROOT / rel), rel


def test_readme_pins_match_canonical_numbers() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for pin in README_PINS:
        assert pin in readme, pin


def test_llms_txt_points_at_agent_instructions() -> None:
    llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
    assert "AGENTS.md" in llms
    assert "MEMORY.md" in llms
