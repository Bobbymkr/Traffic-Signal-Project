"""Regenerate the playground snapshot and every generated document."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "playground" / "tools"


def main() -> int:
    for script in ("snapshot.py", "render.py"):
        result = subprocess.run([sys.executable, str(TOOLS / script)], cwd=REPO, check=False)
        if result.returncode != 0:
            print(f"refresh failed at {script}")
            return result.returncode
    print("playground refreshed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
