"""Print the reproducible training decision from a shadow verdict JSON.

  python scripts/training_gate.py --shadow-json evals/results/shadow.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from adaptive_traffic.core.training_gate import decide_training  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--shadow-json", default=None, help="Phase-3 verdict summary JSON")
    p.add_argument(
        "--queue-rmse", type=float, default=None, help="override RMSE from score_queue.py"
    )
    args = p.parse_args()

    shadow = None
    if args.shadow_json:
        try:
            shadow = json.loads(Path(args.shadow_json).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"invalid shadow JSON: {exc}")
            return 1

    print(json.dumps(decide_training(shadow, args.queue_rmse), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
