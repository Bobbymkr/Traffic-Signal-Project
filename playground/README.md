# Playground

Experimental approaches tested against the canonical system. This page is
**generated** by `playground/tools/render.py`. Edit `MANIFEST.yaml`, an
experiment's `manifest.yaml`, `notes.md`, or a template instead.

Current system source: `2ff2068b` (snapshot generated 2026-12-11T16:49:07+00:00).

| Approach | Status | Dataset | Headline | Gate |
|---|---|---|---|---|
| [Cactus Compute Mirage VLM](experiments/mirage/README.md) | rejected | trafficcam-val-180 | recall 0.18 / precision 0.4814 | FAIL |

## Rules

1. Experiments live here; production code lives in `src/`. Nothing in `src/`
   imports this directory.
2. Every experiment writes the shared result schema and is scored with the
   shared, versioned matcher.
3. Results are immutable and record the baseline snapshot they were measured
   against.
4. When the canonical system changes, run `make playground-refresh`. The
   snapshot and all docs regenerate; old results are stamped stale, not
   rewritten.

## Commands

```bash
make playground-refresh   # regenerate snapshot and docs
make playground-check     # validate manifests, paths, freshness
```
