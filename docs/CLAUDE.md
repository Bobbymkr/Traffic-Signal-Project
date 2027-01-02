# Project context — Adaptive Traffic Signal Timer

This repository is the Adaptive Traffic Signal Timer: video frames → vehicle
detection → per-approach counts → green time → advisory NTCIP write.

There is no Jetro platform here. There is no sign-in, no `jet_render`,
`jet_canvas`, `jet_query`, `jet_exec`, `jet_parse` or `jet_template`.

## Where the real rules live

- `../AGENTS.md` — verification gates, graphify rules, skill workflow, dependency rule.
- `../MEMORY.md` — shared memory for all harnesses.
- `VIDEO_TEST_DECISION_RECORD.md` — what was broken, what was decided, what was proved, what is still open. Read this before making a claim about detection or timing.

## Current truth (short)

- Canonical model: `models/registry/india-yolov8n-final/`, six classes
  (`car, motorcycle, bus, truck, bicycle, auto`), fp32 ONNX. Static int8 is
  voided; do not promote it.
- `models/registry/india-yolov8n-trafficcam/` is a local candidate, opt-in via
  `--registry`. It is not canonical.
- The post-count planner uses weighted discharge greens, a demand-share cap,
  clockwise order, and a fail-closed actuation gate. No new algorithm is
  needed to make the video test work.
- Controller writes in the video test go to a mock. A real write needs an
  operator lease, calibration, and a real controller IP.
- GPU training is agent-driven via `scripts/gpu.py` (see `GPU_CLI.md`); a
  second Colab account (`gpu2`, ADC profile with quota project + Colaboratory
  API enabled) was proven 2026-12-14. A finale retrain on gpu2 was stopped
  incomplete — no new weights; the canonical Sept finale above stands.
- Detection is the bottleneck: 25% recall on the repo's flyover sample. The
  system has no travel-direction classification.

## Truth rule

Every number shown in the UI or written to a report is tagged MEASURED (read
from a run), ILLUSTRATION (modelled), or SPEC (not built). No dollars, no
gallons. A verdict is "not checked" without hand counts. Do not claim the
timing is optimal on a run with no ground truth.

## Gates

From `AGENTS.md`, run from the project root on Windows:

```bash
.venv\Scripts\python.exe -m pytest tests/unit tests/integration -q -x --no-header -p no:cacheprovider
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe scripts/bench_sim.py
graphify update .
```

Gate requirement: full `pytest -q` suite passes with `0` skipped (run `pytest -q` for live count).

## Pointers

| Topic | File |
|---|---|
| Decision record and claim limits | `VIDEO_TEST_DECISION_RECORD.md` |
| Measured numbers | `BENCHMARKS.md` |
| Phase status | `MASTER_PLAN.md` section 7 |
| Run one video | `EASY_START_GUIDE.md` |
| Class contract and model limits | `DATASET_SPEC.md` |
| Architecture and dependency rule | `ARCHITECTURE.md`, `../AGENTS.md` |
