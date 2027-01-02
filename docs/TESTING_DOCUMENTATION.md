# Testing Documentation (current as of 2026-09-18 cleanup)

> Pre-cleanup version claimed deleted runners and >95% coverage. It was retired;
> see `docs/TEST_CLEANUP_LOG.md` (pre-rewrite blob `7151494d0a15cf561bed26d17f373c55d86cab3b`).
> This page describes what actually runs today.

## Canonical commands (AGENTS.md — the ONLY verification entry points)

| Command (Windows: run the underlying command directly) | What it proves |
|---|---|
| `pytest tests/unit tests/integration -q -x --no-header -p no:cacheprovider` (`make loop-fast`) | Unit + integration green, <30s target |
| `pytest -q` (`make verify`) | Full suite + `flake8 --max-line-length=100 --extend-ignore=E203,W503 src/adaptive_traffic --count` (`0` errors) |
| `python evals/runner.py` (`make eval`) | 15 scenarios (11 baseline + 4 city profiles) × adaptive/fixed, `dec_p95` regression flag (>10ms fails), >5% wait regression flag |
| `python scripts/bench_sim.py` | Sim throughput (baseline 28,503 steps/s, 57× the 500 target) |
| `python scripts/bench_detect.py --backend onnx --registry models/registry/india-yolov8n-final` | Detection latency on **synthetic noise** (fps varies by hardware; 0 detections expected — NOT a quality proof). For quality: `--frames-dir` on real frames (TrafficCAM val: fp32 finds vehicles on every frame) |
| `python scripts/bench_detect.py --backend onnx --registry models/registry/india-yolov8n-final --frames-dir <dir> [--max-frames N]` | Detection latency + per-frame histogram + per-class counts on disk frames (rendered set or recorded footage) |
| `python scripts/score_queue.py --frames-dir <dir> --labels-dir <labels> [--conf 0.45] [--out-csv out.csv]` | Detector + queue error vs YOLO labels (PROXY — see gaps). With `--gt-csv ground_truth.csv` instead of `--labels-dir`: honest qerr vs hand counts |
| `python scripts/bench_detect.py --stages` | Staged detect+estimate path timing |
| `python scripts/bench_decide.py --counts 50,150,300` | Decide path ~1ms p50 @300 det (6× under 10ms budget) |
| `python scripts/run_closed_loop.py [--frames-dir <dir>] [--max-frames N] [--ntcip-ip <ip>]` | Full loop frames→detect→estimate→decide→actuate (mock STMP by default; real controller via `--ntcip-ip`). Writes are advisory: held frames are safe; exit 1 only on controller write failure. Shows `actuation=sent/held/failed` and `gate=` reason |
| `python scripts/run_shadow.py --frames-dir <dir> [--gt-csv <csv>] [--out-jsonl <path>] [--out-json <path>]` | Shadow run of the full loop with **no controller writes**; logs recommended-vs-actual timing and applies the promotion gate: non-blind detector, queue RMSE ≤ 0.5 vs hand counts, no starved approach. Verdict `INCONCLUSIVE` / `HOLD` / `DEPLOY_CANDIDATE` |
| `python scripts/run_video_loop.py --video <clip> --lease <lease.json> [--live-ntcip] [--calibration <json>]` | Authorized loop. Lease is single-junction, hour-windowed, write-budgeted and activatable only from a `DEPLOY_CANDIDATE` shadow report; any controller/sensor fault revokes it and reverts to the approved plan. `--live-ntcip` requires both `--lease` and `--calibration`. Report carries `held_count`, `failed_count`, `authority_states` |
| `python scripts/training_gate.py [--shadow-json <verdict.json>] [--queue-rmse <rmse>]` | Decides whether Colab T4 time is justified: `NO_TRAINING_NEEDED`, `FIX_SOURCE_FIRST`, `MEASURE_FIRST`, `FIX_POLICY_NOT_MODEL`, `FINE_TUNE_T4`. An explicit `--queue-rmse` is treated as coming from a hand-counted `score_queue.py` run |

## Field-hardening gates (2026-12-09)

- In `production`, direct `POST /signals/{id}/timing` is refused (403) unless `ALLOW_DIRECT_TIMING=true`; use the leased `run_video_loop.py --lease` path. `X-API-Key` is required for timing and SPAT endpoints; dev/staging are unchanged.
- RTSP userinfo is redacted from logs and JSON reports; SNMP no longer fabricates detector data when `pysnmp` is missing; STMP rejects unsolicited/mismatched UDP replies and GET returns `None` instead of a made-up plan.
- An operator lease must now reference an existing shadow report JSON (`DEPLOY_CANDIDATE`) and may pin it with `shadow_sha256`.
- Registry metadata pins `model.onnx` by SHA-256; the ONNX adapter refuses to load a swapped model.
- Queue estimates carry `detections_total` / `detections_matched`; per-frame `roi_miss_ratio` exposes silent ROI drops.
- Body-size containment now uses FastAPI >= 0.165 native limits (app 1 MiB, detection router 8 MiB, 8 files, 4 MiB/part); nginx `10M` remains outer defense.
- SNMP uses pysnmp 7 async SNMPv3 USM; missing credentials mean no detector data and no writes. NTCIP adapters are per-request FastAPI yield dependencies.
- Actuation outcomes are exported as `traffic_actuation_outcomes_total{result,reason}`; dashboard `held_ratio = held / total` is the readiness SLO signal.
- Cosign bundle verification is wired for leases and model blobs; real keyless signing requires `cosign` + CI OIDC and is not active in this repo yet.
| `python scripts/profile_device.py --write` | Tier probe → writes `active_tier` in `configs/device.yaml` |

## Live test inventory

| File | Tests | Proves / does NOT prove |
|---|---|---|
| `tests/unit/test_pipeline.py` (6) | buffer drop-oldest, dual detector-shape normalization, decide hook, drain bounds, worker thread, real-estimator seam | Proves staged pipeline seams. Keep. |
| `tests/unit/test_onnx_adapter.py` (2) | native-layout decode, export-layout transpose via fake session | Locks a real export bug. Keep. |
| `tests/unit/test_tensorrt.py` (8) | provider gate, cache key, fp32/int8 selection, factory fallback/paths — all mocked | Proves wiring only. On-device latency pending Jetson hardware. Keep with that label. |
| `tests/unit/test_monitoring.py` (4) | `observe`/`timed` record, disabled-mode silence, `/metrics` endpoint | Keep. |
| `tests/unit/test_prepare_dataset.py` (8) | VOC split-nesting + BOM bugs, class mapping, calibration sampler | Locks real pilot bugs. Keep. |
| `tests/integration/test_ntcip.py` (20) | STMP SET/GET, SNMP status/faults/counters, J2735 BSM/SPAT/MAP, full-stack + disconnect fallback — all `Mock*` adapters | Proves protocol logic. No real controller/RSU touched. Keep. |
| `tests/integration/test_closed_loop.py` (4) | Canned-detect full loop (cycle math, STMP receipt), demand-steering (`1_green` on east-only demand), empty-frame hold, real-int8-model E2E | First whole-path test; bridge is `core/closed_loop.py`. Keep. |
| `tests/integration/test_stmp_wire.py` (8) | Real adapter vs fake UDP controller: header/OID/varbind bytes, long-form lengths, SET success, tid sequencing, fast timeout-false, GET-defaults stub documented | Found + fixed 2 wire bugs (OID continuation bits, >255B SET crash). Keep. |
| `tests/integration/test_detection_api.py` (3) | FastAPI `/detect` & `/detect/batch` ONNX inference, corrupt-image 400, camera history/counts, real TrafficCAM ONNX smoke test | Proves API inference wiring on real frames; live RTSP ingestion tested separately. Keep. |
| `tests/unit/test_video_runner.py` (4) | `cv2.VideoCapture` stream loop, `run_frame` closed-loop integration, stride, phase-end `detection_time` window, missing-file error | Proves video/RTSP runner pipeline on synthetic MP4 clips; live municipal RTSP streams pending access. Keep. |
| `tests/unit/test_junction_calibration.py` (2) | 4-point pixel-to-meter homography, ROI polygon filtering, JSON round-trip with `QueueEstimator` | Proves site calibration math; physical junction hand-count ground truth pending site video. Keep. |
| `tests/performance/test_performance.py` (3) | `TestSystemStress`: threads×FFT, memory-growth loop, alloc-then-free recovery | Synthetic load only — says nothing about detect/estimate/decide throughput. Weak; real perf signal is `bench_*` + eval. |
| `tests/unit/test_bench_footage.py` (6) | `load_frames` sort/limit/corrupt-skip, histogram quantiles, weather-tag parse, RMSE/MAE/bias, YOLO-GT counting, hand-count CSV parse | Pure helpers, no model. Keep. |
| `tests/unit/test_policies.py` (10) | weighted discharge math, class aliases + city override, factory defaults/legacy escape, clockwise skip/hold, argmax parity + starvation, demand-share cap, route-scoped manual-suppresses-EVP, estimator `by_class`, mixed-class engine green, manual hold | Proves policy seams without model/camera. Keep. |
| `tests/security/test_security.py` (4) | masking toy dicts, protocol allow-list, log-pattern scan, sanitizer unit | Generic helpers only; production API auth, bounded inputs, STMP sender checks, and lease integrity live in `tests/unit/test_security_hardening.py` (14) and `tests/integration/test_analytics_api.py` (4). |
| `tests/unit/test_ui_api_routes.py` (3) | every route the UI lists is served by the FastAPI app, every served route is listed, known HTTP verbs | Locks the UI's API table to the real app in both directions, so the dashboard cannot claim routes that do not exist. Keep. |
| `tests/unit/test_ui_india_costs.py` (10) | Indian digit grouping (1,23,45,678), lakh/crore compaction, hour units, carbon value derived from the IISD USD figure, per-city fuel coverage incl. tier-2 fallback, rates line carries the as-of date, gallon constant, and **no `$` or `gal` in any rendered view** | Locks the dashboard to Indian units and dated rates, and keeps US dollars/gallons out of the UI. Keep. |
| `tests/unit/test_robustness_eval.py` (2) | `RobustnessEvaluator.evaluate()` end-to-end with `WebsterController` + legacy `src/ui/` absence and repo link check | Proves incident perturbation wiring + clean UI footer. Keep. |
| `tests/unit/test_gpu_cli.py` (32) | `scripts/gpu.py` notebook prep (params injection incl. bare-string auto-quote + last-assignment, paren-aware download neutralize, cleanup-first ordering), argv-recording fake-colab train/smoke flows (provision/download/stop, SHA, keep-on-failure, upload retries, heartbeat), promote staging, status/stop/checkpoint/inspect/logs/usage | Fake-backend only — no real Colab spend in tests; live verification is via ledger evidence in `evals/results/gpu_jobs/`. Keep. |

## Known gaps (lab-only status)

1. ~~`bench_detect` runs on random noise~~ DONE (footage path exists) — but the
   rendered set is unsuitable for quality: near-black schematics, mean 0.47
   labels/frame, photo-trained int8 detects 0/576 (see BENCHMARKS.md queue-proxy
   table). First honest qerr still needs phone footage + `--gt-csv` (protocol below).
2. `evals/runner.py` incidents are approximated (`sensor_failure→waterlogged`,
   `lane_block→0.3× rate`) — now labeled `incident_model: synthetic-approx:*`
   per scenario + a `notes` field in every scorecard since 2026-09-18.
3. Lab slice of the closed loop DONE (`core/closed_loop.py` + `run_closed_loop.py` + 12 tests). Remains for hardware: real-controller STMP (`--ntcip-ip`, untested), on-device TensorRT latency, camera-feed runner (the `run_worker` primitives are tested; no live capture thread exists yet).
4. Tier-low hybrid detector trigger: eval `qerr` > 0.5 RMSE (`docs/device-tiers.md`). Not yet measured on real footage — `score_queue.py` gates its verdict on detector non-blindness so a blind run reads INCONCLUSIVE, never FIRES.

## Phone-footage protocol (the real Phase B qerr — no hardware needed)

1. Capture: phone on tripod/balcony, fixed mount overlooking one approach, 720p,
   10 min covering one full peak (or 2×5 min peak/off-peak). Note height,
   direction, weather, time in the run log.
2. Extract 50 frames evenly spaced: `python -c` with cv2 (`VideoCapture` +
   `CAP_PROP_POS_FRAMES`) or any frame tool into `footage/<run>/frames/`.
3. Hand-count queued vehicles per frame into `footage/<run>/ground_truth.csv`:
   `frame,count` header, one row per frame (queue = stopped/creeping vehicles
   behind the stop line, both directions summed — must match the estimator's
   `total_vehicles` definition).
4. Run once per threshold: `python scripts/score_queue.py --frames-dir footage/<run>/frames --gt-csv footage/<run>/ground_truth.csv --conf 0.45 --out-csv evals/results/queue_phone_<run>_045.csv` (repeat with `--conf 0.5`).
5. Record the RMSE row in BENCHMARKS.md. If queue RMSE > 0.5 with a non-blind
   detector, the tier-low hybrid trigger FIRES.

## Metric & class terminology (avoiding term drift)

| Term | Exact meaning | Source |
|---|---|---|
| `queue_error` | Simulation-internal mean `|true_queue_length - observed_queue_length|` caused by synthetic weather/encroachment drops | `evals/runner.py` |
| `queue RMSE` | Camera-estimated queue count vs ground-truth hand count (`--gt-csv`) or YOLO label proxy (`--labels-dir`, which counts all visible vehicles, not queue-zone only) | `scripts/score_queue.py`, `scripts/run_shadow.py` |
| Model classes vs headway keys | Detector emits `car, motorcycle, bus, truck, bicycle, auto`; timing policy discharges `car, two_wheeler, bus, truck, cycle, autorickshaw` (unknown classes map to `unknown` with `0.0s` headway) | `configs/classes.yaml`, `core/control/policies.py` |

## Policy

Delete stale tests; don't quarantine them. Every deletion gets a row in
`docs/TEST_CLEANUP_LOG.md` with blob hash + restore command.
