"""Tests for scripts/md_to_pdf.py (HTML rendering only, no browser, no PDF)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from md_to_pdf import render_html  # noqa: E402

SAMPLE = """# Role Doc 1: Decide and Check

*Owner: Kunj*
*For: Staff Engineer*

| Part | Roles |
|---|---|
| 1. Decide | 1, 2, 4 |

- one
- two

```
make verify
```
"""


def test_title_and_owner_line_kept_apart():
    html = render_html(SAMPLE)
    assert "<title>Role Doc 1: Decide and Check</title>" in html
    assert "Owner: Kunj</em><br" in html  # single newline survives as a break


def test_table_and_code_block_render():
    html = render_html(SAMPLE)
    assert "<table>" in html and "<th>Part</th>" in html
    assert "<pre><code>make verify" in html


def test_lists_and_emphasis_render():
    html = render_html(SAMPLE)
    assert "<li>one</li>" in html
    assert "<em>Owner: Kunj</em>" in html


def test_plain_text_is_not_dropped():
    html = render_html("Just a sentence.\n")
    assert "Just a sentence." in html
