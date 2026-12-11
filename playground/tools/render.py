"""Render generated playground docs from manifests, results and snapshot."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PLAYGROUND = REPO / "playground"
sys.path.insert(0, str(REPO / "playground" / "shared"))

from canonical import CANONICAL_PATHS  # noqa: E402


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _fill(template: str, context: dict[str, str]) -> str:
    out = template
    for key, value in context.items():
        out = out.replace("{{" + key + "}}", str(value))
    return out


def _result_rows(path: Path) -> str:
    data = _read_json(path)
    rows = data if isinstance(data, list) else [data]
    lines = []
    for row in rows:
        if not row:
            continue
        lines.append(
            f"| {row.get('iou', '-')} | {row.get('tp', '-')} | "
            f"{row.get('recall', '-')} | {row.get('precision', '-')} | "
            f"{row.get('class_accuracy', '-')} | {row.get('extra_objects', '-')} |"
        )
    return "\n".join(lines) or "| - | - | - | - | - | - |"


def main() -> int:
    snapshot = _read_json(PLAYGROUND / "system_snapshot.json")
    manifest = yaml.safe_load((PLAYGROUND / "MANIFEST.yaml").read_text(encoding="utf-8"))
    current_sha = snapshot.get("system_source_sha", "")
    model = snapshot.get("model", {})
    timing = snapshot.get("timing", {})
    baseline = snapshot.get("baseline_metrics", {})

    index_rows = []
    for entry in manifest.get("experiments", []):
        exp_dir = PLAYGROUND / entry["path"]
        exp_manifest = yaml.safe_load((exp_dir / "manifest.yaml").read_text(encoding="utf-8"))
        decision = _read_json(exp_dir / "results" / "decision.json")
        score = _read_json(exp_dir / "results" / "score.json")
        rows = score if isinstance(score, list) else [score]
        headline = "-"
        if rows:
            headline = (
                f"recall {rows[0].get('recall', '-')} / precision {rows[0].get('precision', '-')}"
            )
        index_rows.append(
            f"| [{exp_manifest['title']}]({entry['path']}/README.md) | "
            f"{exp_manifest['status']} | {exp_manifest['dataset_id']} | {headline} | "
            f"{decision.get('status', '-')} |"
        )

    root_context = {
        "system_sha": current_sha[:8] or "unknown",
        "generated_at": snapshot.get("generated_at", "unknown"),
        "index_rows": "\n".join(index_rows) or "| none | - | - | - | - |",
    }
    root_tpl = (PLAYGROUND / "README.md.tpl").read_text(encoding="utf-8")
    (PLAYGROUND / "README.md").write_text(_fill(root_tpl, root_context), encoding="utf-8")

    exp_tpl = (PLAYGROUND / "templates/experiment/README.md.tpl").read_text(encoding="utf-8")
    for entry in manifest.get("experiments", []):
        exp_dir = PLAYGROUND / entry["path"]
        exp_manifest = yaml.safe_load((exp_dir / "manifest.yaml").read_text(encoding="utf-8"))
        decision = _read_json(exp_dir / "results" / "decision.json")
        notes = (exp_dir / "notes.md").read_text(encoding="utf-8").strip()
        baseline_fingerprint = exp_manifest.get("baseline_fingerprint")
        if baseline_fingerprint:
            freshness = (
                "FRESH" if baseline_fingerprint == snapshot.get("source_fingerprint") else "STALE"
            )
        elif exp_manifest.get("baseline_snapshot") == current_sha:
            freshness = "FRESH"
        else:
            freshness = "UNKNOWN"
        context = {
            "title": exp_manifest.get("title", exp_manifest.get("id", "")),
            "status": exp_manifest.get("status", "unknown"),
            "freshness": freshness,
            "dataset_id": exp_manifest.get("dataset_id", ""),
            "decision_status": decision.get("status", "not recorded"),
            "decision_reason": decision.get("reason", "no decision recorded"),
            "promotion_pr": exp_manifest.get("promotion_pr") or "none",
            "result_rows": _result_rows(exp_dir / "results" / "score.json"),
            "baseline_recall": baseline.get("recall", "-"),
            "baseline_precision": baseline.get("precision", "-"),
            "baseline_snapshot": str(exp_manifest.get("baseline_snapshot", ""))[:8],
            "model_name": model.get("name", "-"),
            "model_map50": model.get("mAP50", "-"),
            "device_tier": snapshot.get("device_tier", {}).get("active_tier", "-"),
            "cycle_budget_s": timing.get("cycle_budget_s", "-"),
            "system_sha": current_sha[:8] or "unknown",
            "commands": "\n".join(f"```bash\n{c}\n```" for c in exp_manifest.get("commands", [])),
            "notes": notes,
        }
        (exp_dir / "README.md").write_text(_fill(exp_tpl, context), encoding="utf-8")
        print(f"rendered {entry['path']}/README.md [{context['freshness']}]")

    print(f"canonical sources: {', '.join(CANONICAL_PATHS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
