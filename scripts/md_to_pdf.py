"""Convert Markdown docs to phone-friendly PDF (one page per file, no browser UI).

Markdown is plain text: readable in a phone text app, but tables, code blocks and
headings all collapse into raw punctuation. PDF keeps the layout and opens on any
phone without an app install.

Usage:
  .venv\\Scripts\\python.exe scripts/md_to_pdf.py docs/roles/*.md

Uses the system Chrome/Edge in headless mode. No new dependency: markdown-it-py is
already in the venv (pulled in by the notebook stack).
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from markdown_it import MarkdownIt

CHROME_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

CSS = """
body { font-family: -apple-system, "Segoe UI", Arial, sans-serif;
       font-size: 15px; line-height: 1.55; color: #111; margin: 0; }
h1 { font-size: 26px; margin: 0 0 4px; }
h2 { font-size: 20px; margin: 22px 0 8px; border-bottom: 1px solid #ddd; padding-bottom: 3px; }
h3 { font-size: 17px; margin: 18px 0 6px; }
p, li { margin: 6px 0; }
em { color: #444; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 13px; }
th, td { border: 1px solid #ccc; padding: 5px 7px; text-align: left; vertical-align: top; }
th { background: #f3f3f3; }
tr { page-break-inside: avoid; }
code { background: #f3f3f3; padding: 1px 4px; border-radius: 3px; font-size: 12px; }
pre { background: #f6f6f6; padding: 9px; border-radius: 4px; overflow-wrap: anywhere;
      white-space: pre-wrap; font-size: 11.5px; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
hr { border: 0; border-top: 1px solid #ddd; margin: 18px 0; }
blockquote { border-left: 3px solid #ccc; margin: 8px 0; padding-left: 10px; color: #444; }
@media screen { body { padding: 14px 16px 40px; max-width: 760px; margin: 0 auto; } }
@page { margin: 16mm 14mm; }
"""

HTML = """<!doctype html><html><head><meta charset="utf-8">
<title>{title}</title><style>{css}</style></head><body>{body}</body></html>"""


def render_html(md_text):
    """Markdown -> full HTML document with the phone-readable stylesheet."""
    # breaks: keep one source line per line (the header block is single-newline separated)
    md = MarkdownIt("commonmark", {"breaks": True}).enable(["table", "strikethrough"])
    body = md.render(md_text)
    title = next((ln[2:].strip() for ln in md_text.splitlines() if ln.startswith("# ")), "Doc")
    return HTML.format(title=title, css=CSS, body=body)


def find_browser():
    for path in CHROME_CANDIDATES:
        if Path(path).is_file():
            return path
    for name in ("chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("FAIL: no Chrome or Edge found; cannot print PDF.")


def convert(md_path, out_path=None, browser=None):
    """Render one .md file to .pdf. Returns the pdf path. Raises on empty output."""
    md_path = Path(md_path)
    out_path = Path(out_path) if out_path else md_path.with_suffix(".pdf")
    browser = browser or find_browser()
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "doc.html"
        html_path.write_text(render_html(md_path.read_text(encoding="utf-8")), encoding="utf-8")
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--virtual-time-budget=3000",
                f"--print-to-pdf={out_path.resolve()}",
                html_path.resolve().as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
    if not out_path.is_file() or out_path.stat().st_size < 1000:
        raise RuntimeError(f"PDF looks empty: {out_path}")
    return out_path


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    browser = find_browser()
    for name in argv:
        src = Path(name)
        if not src.is_file():
            print(f"skip (not a file): {src}")
            continue
        pdf = convert(src, browser=browser)
        print(f"{src} -> {pdf} ({pdf.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
