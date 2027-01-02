# Benchmarks

> Update this file on every `make bench-sim` run and every Phase 5 ladder step.
> Machine: dev workstation (Windows, Python 3.11.15, venv). Fixed seed=42 for sim.

## Current Truth Summary (read first)

| Axis | Current Verified Status | Source |
|---|---|---|
| **Canonical detector** | `models/registry/india-yolov8n-final/` **FP32 ONNX** (`0.8477` BMD-45 10k mAP50, `5.1–8.2 fps` CPU). Shipped INT8 is voided; `v6b` INT8 (`0.8224`) missed `-0.02` gate and stays unstaged/not promoted. | `metadata.json`, `configs/device.yaml` |
| **TrafficCAM cross-domain** | `0.488` mAP50 (finale) / `0.635` (local TrafficCAM candidate); 180-frame recall `0.267` @ IoU 0.6 (`0.954` precision). | `scripts/score_registries.py` |
| **Eval matrix (`make eval`)** | **15/15 adaptive wins** (**+5.4% to +80.5%** wait reduction, `dec_p95_ms <= 0.15 ms`) with real `all_red` clearance (`scorecard_1798623655.json`). | `evals/runner.py` |
| **Sim / decide throughput** | `5,534–28,503 steps/s` (`bench_sim.py`); decide path `2.16 / 2.93 ms` p50/p95 @ 300 detections (`bench_decide.py`, `<10 ms` budget). | `scripts/bench_*.py` |
| **Field limits** | Mock STMP by default; real controller hardware, live municipal RTSP feeds, and Jetson TensorRT latency remain hardware/site-pending. | `docs/VIDEO_TEST_DECISION_RECORD.md` |

*(Historical log and chronological measurements follow below.)*

## Sim Throughput (`make bench-sim`)

| Date | Config | steps/s | vehicles_completed | avg_wait_s | Notes |
|------|--------|---------|--------------------|------------|-------|
| 2026-08-26 | baseline (pre-vectorization) | 28,503 | 84 | 16.72 | pure-Python engine, default generation rates |

Target: ≥500 steps/s → **baseline already 57× above target.** Rust/Numba rung likely
unnecessary; NumPy vectorization still planned if eval matrix wall-time demands it.

## Detection (`make bench-detect`)

| Date | Backend | fps | Notes |
|------|---------|-----|-------|
| 2026-09-04 | onnx int8 (india-yolov8n, CPU) | 0.68 | 1477ms/frame on 20 synthetic-noise frames; 0 detections expected on noise. First run against a REAL trained artifact (Option A pilot, mAP50 0.98). NOTE: this int8 is a DYNAMIC-quant fallback — cell 17's FrameReader init-order bug broke static quant (fixed 2026-09-05, verified static 12.3→3.4MB locally; first true static artifact lands with the Option B run). Rerun on captured frames when available. |
| 2026-09-04 | trained model quality (Colab T4, HeTra pilot) | — | overall mAP50 0.9816; auto 0.9744; car 0.9896; bus 0.9810. Gate (0.50/0.35) PASSED. Val split covered only car/bus/auto — full 6-class coverage needs BMD-45 (Option B). |
| 2026-09-10 | trained model quality (8-loop BMD-45 chain, official val anchor) | — | 0.7949→0.8041→0.8085→0.8155→0.8206→0.8249→0.8285→**0.8293** overall; all 6 classes measured every loop; bicycle 0.5635→0.6561; no forgetting; static int8 throughout. Winner: models/registry/india-yolov8n-bmd/ (wired as low-tier default in device.yaml). |
| 2026-09-10 | onnx int8 static (india-yolov8n-bmd, CPU) | 3.14 | 319ms/frame on 20 synthetic-noise frames (vs 0.68 fps for the dynamic-fallback pilot int8 — static quant confirmed faster). 0 detections expected on noise. |
| 2026-09-13 | onnx int8 static (india-yolov8n-final, CPU) | 4.98 | 200.6ms/frame on 20 synthetic-noise frames (polish did not regress latency; vs 3.14 fps for loop-8). Finale mAP50 0.8477 full-val. |
| 2026-09-13 | trained model quality (finale joint polish, full 10k val) | — | **0.8477 overall (+0.0184 vs loop-8 0.8293 anchor, full-val)**; per-class car 0.9189 auto 0.9171 moto 0.8887 bus 0.846 truck 0.8294 bicycle 0.6859; 5ep low-LR from loop-8. |
| 2026-09-18 | onnx int8 static (india-yolov8n-final, CPU, `--frames-dir`) | 4.96 | 201.5ms/frame on 576 rendered test frames (`data/synthetic_india_yolo/images/test`); `det_total=0`, 576/576 zero-frames. Latency matches the noise row — but the renders are near-black schematics (mean 0.47 labels/frame, few-px boxes), so the photo-trained model is blind here. Verdict: `--frames-dir` path proven, renders unsuitable for quality; recorded phone footage is the real next source. |
| 2026-09-21 | onnx fp32 (india-yolov8n-final, CPU, `--frames-dir` renders) | 10.24 | 97.6ms/frame on the same 576 renders; still `det_total=0` — now with a *working* model (see §Detector QA below), so the renders-unsuitable verdict is re-confirmed on solid ground, not on a dead artifact. |
| 2026-09-21 | onnx fp32 (india-yolov8n-final, CPU, `--frames-dir` TrafficCAM val) | 5.1–8.2 | 123–197ms/frame on 180 real Indian CCTV frames; `det_total>0`, zero zero-frames. First real quality signal (see queue-proxy rows below). |

## Decide Path (`scripts/bench_decide.py`)

| Date | Detections | estimate | +state | +decide | total p50 | total p95 | Budget |
|------|-----------|----------|--------|---------|-----------|-----------|--------|
| 2026-09-10 | 50 | 0.18ms | ~0ms | 0.02ms | 0.18ms | 0.28ms | <10ms PASS |
| 2026-09-10 | 150 | 0.48ms | ~0ms | 0.03ms | 0.48ms | 0.66ms | <10ms PASS |
| 2026-09-10 | 300 | 0.98ms | ~0ms | 0.02ms | 1.02ms | 1.68ms | <10ms PASS (6× headroom) |
| 2026-09-13 | 50 | 0.30ms | ~0ms | 0.04ms | 0.30ms | 0.45ms | <10ms PASS |
| 2026-09-13 | 150 | 0.81ms | ~0ms | 0.03ms | 0.56ms | 0.93ms | <10ms PASS |
| 2026-09-13 | 300 | 1.13ms | ~0ms | 0.02ms | 1.11ms | 1.83ms | <10ms PASS (5× headroom) |
| 2026-09-21 | 50 | 0.30ms | ~0ms | 0.04ms | 0.30ms | 0.54ms | <10ms PASS |
| 2026-09-21 | 150 | 0.74ms | ~0ms | 0.03ms | 0.82ms | 1.28ms | <10ms PASS |
| 2026-09-21 | 300 | 2.01ms | ~0ms | 0.06ms | 2.16ms | 2.93ms | <10ms PASS (3× headroom) |

Estimator scales ~3.3µs/detection (linear); decide path flat ~0.02ms.
Verdict: Steps 3–4 (estimator optimization) NOT needed — budget met with 6×
headroom at 300 boxes. Effort goes to durations (Step 1) + event triggering
(Step 2) + eval latency columns (Step 4).

2026-09-21: estimate @300 rose 1.13→2.01ms from per-class queue aggregation
(`by_class` for the weighted green policy). Budget still met 3× — no action.

## Policy Ports (2026-09-21, plug-and-play timing)

`core/control/policies.py`: HeadwayTable (per-class discharge seconds, city-
overridable) + Green (weighted discharge) + Order (clockwise default, argmax
legacy) + Cap (dynamic demand-share) + Emergency/Manual priority + MARL
`Independent` slot. Engine delegates via injected policies; legacy behavior is
one config away (`green_policy=flat, order_policy=argmax, cap_policy=fixed_max`).
`QueueEstimate.by_class` feeds class mix through `closed_loop.inject_estimate`
(typed vehicles, all-CAR fallback for old estimates).

Attribution (trimmed 1500-step runs): weighted+argmax+share == legacy to the
digit on sim traffic (mixed sim fleets average ~2.0s/veh; share cap rarely
binds) — the duration/cap change is neutral in sim and only bites with real
detector class mixes. The 4 eval regressions are 100% the clockwise order:
5-way (4 groups × 15s floor rotation) +29%, saturated 4-way waterlogged
+9–18% (strict alternation vs greedy back-to-back service). Still beats fixed
19–75% everywhere; `dec95_a` ≤0.11ms. Clockwise is the operator requirement
(predictable right-hand rule, smooth transitions); argmax stays one flag away.
Mid-phase preempt (>25% imbalance) partially offsets heavy-direction waits.

## Adaptive Durations (Steps 1+2+4, 2026-09-10)

Final formula (engine `_group_green_times`): `green = max(15s floor,
min(50s, queued × 2.0s + 2s startup))`, Indian 7–50 bounds, order = argmax
demand + starvation bound (forced service after a full rotation) + zero-skip,
mid-phase preempt past min-green on >25% imbalance. Eval `dec95_a` ≤0.08ms
everywhere (budget <10ms met ~125×).
Design iterations measured on x3way (fixed baseline 8.7): fixed-split 6.0 →
naive proportional 7.8 (singleton starvation: pair-sum always beats singleton)
→ discharge-following 5.6 but light-4way chopped (9.3, lost-time overhead) →
**+15s efficiency floor: 4.0**. Final matrix: adaptive beats fixed in ALL 11
scenarios (deltas +2.9% … +79.6%); scorecard carries `dec_p50/p95_ms` with a
>10ms regression flag.

## Test Suite Wall Time

| Date | Scope | Wall |
|------|-------|------|
| 2026-08-26 | unit+integration (`loop-fast` scope) | 7.4s PASS (<30s target) |
| 2026-08-26 | unit+integration (post engine refactor) | 1.1–1.5s PASS |

## Eval Matrix (`make eval`)

| Date | Scenarios | Wall | Notes |
|------|-----------|------|-------|
| 2026-08-26 | 11 scenarios × {adaptive, fixed} multiprocess | 22.4s | first scorecard: evals/results/scorecard_*.json |
| 2026-09-21 | 11 scenarios × {adaptive, fixed} multiprocess | 12.5s | policy-ports run (`evals/results/scorecard_1789972903.json`): 11/11 adaptive wins (deltas +19.3% … +75.2%), `dec95_a` ≤0.11ms; 4 regressions vs argmax run flagged above (order-policy cost, accepted) |
| 2026-12-30 | 15 scenarios (11 baseline + 4 city profiles) | 10.4s | Phase C-cal run (`evals/results/scorecard_1798620586.json`): 15/15 adaptive wins (deltas +3.5% … +78.5%, 4 city profiles +11.4% … +41.4%), `dec95_a` ≤0.12ms. 5 physics-corrected wait deltas vs pre-fix `scorecard_1792164898.json` accepted & attributed (`disciplined` RLV 0.225→0.05, `aggressive_metro` preset fidelity, `waterlogged` usable lane fraction 0.5 now enforced). |
| 2026-12-30 | 15 scenarios (Segment 1A clearance) | 7.7s | Segment 1A run (`evals/results/scorecard_1798622584.json`): **15/15 adaptive wins** (deltas **+5.4% … +80.5%**, 4 city profiles +37.4% … +57.5%), `dec95_a` ≤0.10ms. Enforced real `all_red` clearance in `Intersection.phase_sequence`, safe EVP clearance via yellow+all-red, hold-green without pointless yellow/all-red flash when all demands are zero, and floor-respecting asymmetric `_maybe_preempt`. |

Headline findings (see scorecard): adaptive scheduling cuts avg waiting time 76.5% on
5-way and 31% on 3-way; fixed-time competitive on balanced 4-ways. Queue-estimation
error scales with weather/degradation: 0.00 (clear/disciplined) → 0.76 (waterlogged)
→ 1.32 (5-way monsoon, fixed).

## Phase Histograms (Step 2, 2026-09-18)

`core/monitoring.py`: four `traffic_<stage>_seconds` Histograms
(detect/estimate/decide/actuate) wired by one `@observe` decorator at each
bench boundary — both `detect()` adapters, `estimate_from_detections`,
engine `_refresh_green_plan` + `_next_phase`, engine `_update_lane_signals`
+ STMP `set_phase_timing` (mocks excluded). Scrape at
`GET /api/v1/metrics` (404 when `prometheus_enabled=false`; requires `X-API-Key` in production).

Overhead unmeasurable: bench_decide @300 det 1.11/1.83ms p50/p95 (09-13) →
0.93/1.19ms (09-18); the delta is run-to-run variance (±10% band), not the
~µs histogram observe. Eval still 11/11 adaptive wins, wall 18.7s.

## Staged Pipeline (Step 3, 2026-09-18)

`core/pipeline.py`: `DropOldestBuffer` (bounded, never blocks; counters
received/dropped/served) + `StagedPipeline.process()` (inline
detect→estimate→decide with per-stage ms). Dual DetectorPort return shapes
(DetectionResult vs legacy List) normalized once at the seam. No live caller
yet — API serves mocks, sim is synthetic — so the worker loop exists for the
future edge runner, covered by unit tests (11 new: buffer, stages, shapes,
thread, /metrics).

`bench_detect --stages` first row (onnx int8, synth noise): detect
233.6ms/frame vs plain-path 216.8ms same day — same variance band as the
canonical 4.98 fps row; estimate 0.055ms (0 dets on noise; scales ~3.3µs/det
per the Decide-Path table). Methodology note: an early version of this flag
submitted all frames up front and divided by n while the buffer held 4 —
caught by the numbers, fixed to inline `process()` per frame.

## Queue-Error Proxy (`scripts/score_queue.py`, Phase B 2026-09-18)

Labels-as-GT on the 576 rendered test frames (proxy: labels count ALL visible
vehicles, estimator counts queue-zone only — expect systematic undercount):

| Conf | det RMSE/MAE/bias | queue RMSE/MAE/bias | Per-weather queue RMSE (clear/light/monsoon/waterlogged) | Trigger |
|------|-------------------|---------------------|----------------------------------------------------------|---------|
| 0.45 | 0.788/0.465/-0.465 | 0.788/0.465/-0.465 | 0.95 / 0.81 / 0.58 / 0.76 | INCONCLUSIVE |
| 0.50 | 0.788/0.465/-0.465 | 0.788/0.465/-0.465 | 0.95 / 0.81 / 0.58 / 0.76 | INCONCLUSIVE |

Identical rows = detector found 0/576 (threshold irrelevant when blind). The
0.788 RMSE is pure domain gap (bias −0.465 = GT mean), NOT interpolation error,
so the 0.5 hybrid trigger is **undecided, not fired** — the script gates the
verdict on detector non-blindness. Per-frame rows in
`evals/results/queue_proxy_conf04{5,0}.csv`. First honest qerr needs phone
footage + `--gt-csv` hand counts (protocol in TESTING_DOCUMENTATION.md).

> WARNING 2026-09-21 correction: those two proxy rows were computed with the
> **degenerate int8** (all-zero scores — see §Detector QA below), so the
> RMSE numbers are invalid, not just proxy-limited. Real fp32 proxy rows
> follow in the TrafficCAM table. The renders-unsuitable verdict itself was
> re-confirmed with working fp32 (0/576 again).

## Queue-Error on Real Footage (TrafficCAM val, fp32, 2026-09-21)

First honest detector+queue numbers on real Indian CCTV (180 val frames,
local run, GT = converted 6-class labels):

| Conf | det RMSE/MAE/bias | queue RMSE/MAE/bias | det hist | queue zeros |
|------|-------------------|---------------------|----------|-------------|
| 0.45 | 28.69/24.29/−23.76 | 28.89/24.91/−24.38 | p50 7, max 12, 0 zeros | 15/180 |

Greedy IoU≥0.5 class-aware matching on 50 frames @conf 0.25: P=0.836 R=0.384
F1=0.527 (NMS iou threshold 0.45/0.6/0.7 all F1≈0.52–0.53 — NMS is not the
lever; small-object recall is). Caveats: labels count ALL visible vehicles
vs queue-zone-only estimation (structural undercount bias); estimator
geometry is still 640×480-hardcoded while frames are 1080p (coarse
lane/direction buckets — per-camera calibration is the follow-up). The
hybrid-trigger FIRE on this proxy row is **not actionable** — the 0.5 trigger
is calibrated for hand-count `--gt-csv` GT with a matching queue definition.

## TrafficCAM Candidate (2026-09-21, NOT promoted)

`notebooks/training_output_zips/trafficcam_candidate_2026-09-21.zip` (local-only,
gitignored like all training zips): 10-ep T4 polish from `best_f007.pt`,
12.3MB fp32 + 3.4MB int8. Local 50-frame val sample @conf 0.45, greedy IoU≥0.5:

| Model | max score | det | P | R | F1 | fps CPU |
|---|---|---|---|---|---|---|
| finale fp32 (canonical) | 0.899 | 415 | 0.923 | 0.163 | 0.278 | 7.4 |
| candidate fp32 | 0.959 | 446 | 0.868 | 0.165 | 0.277 | 7.3 |
| candidate int8 (alive, non-zero) | 0.964 | 441 | 0.878 | 0.165 | 0.278 | 0.76 |

Verdict: **finale stays canonical.** TrafficCAM F1 ties (0.277 vs 0.278, noise);
candidate int8 is quality-alive but 10× too slow for low-tier (0.76 vs 5 fps
target — dynamic-quant matmuls lose on this 3M-param model); BMD-45
no-forgetting anchor unmeasured locally. Promote only on: TrafficCAM F1 up +
BMD-Val within −0.02 + int8 ≥4.5fps.

## Head-to-Head on TrafficCAM Val (2026-09-21, same 180 frames)

Finale ONNX measured locally (`yolo val`, CPU): **mAP50 0.488** vs the run
log's candidate **0.635** (car .582 / moto .633 / bus .541 / truck .696 /
auto .728; bicycle has 0 val instances — unvalidated for both). That is
+0.147 (+30% relative) on the new domain: the fine-tune genuinely learned
TrafficCAM. It does NOT clear the BMD no-forgetting anchor (unmeasurable
locally — 153GB BMD val not on hand), so the candidate is staged as a
**local-only alternative registry** `models/registry/india-yolov8n-trafficcam/`
(gitignored; provenance in its metadata.json + the training zip): usable today
via `--registry models/registry/india-yolov8n-trafficcam` for head-to-head
evals, wired to nothing by default. Canonical path unchanged.

Training notes from the run log (20ep — operator edit, not the notebook's 10):
`optimizer=auto` silently overrode `lr0=0.002`/momentum → AdamW(lr=0.001);
ultralytics removed duplicate labels on ~20 frames (source annotation
duplicates, harmless); 6.5% of train frames are `UCF_*`-prefixed
(non-Indian subset — val is pure-Indian: BLR/Mumbai/NITK4/Noida); static quant
degenerate a second time → dynamic fallback won (max score 0.917, recipe now
recorded as `quant_kind` in Cell 5 metadata).

## Detection Recall on BLR Flyover Frames (2026-12-09, 6 frames)

Local measurement, not a formal eval: 6 BLR TrafficCAM frames, 281 labelled
vehicles (pedestrians excluded), greedy one-to-one match at box IoU 0.5. Uses
the shipped ONNX adapter after the letterbox fix. The clip is a flyover shot,
not a stop-line camera, so these numbers describe that domain only.

| Config | Predicted | Matched | Recall | Precision |
|--------|----------:|--------:|-------:|----------:|
| finale, IoU 0.45 (old default) | 48 | 46 | 0.164 | 0.958 |
| finale, IoU 0.6 | 69 | 67 | 0.238 | 0.971 |
| TrafficCAM candidate, IoU 0.6 | 71 | 70 | 0.249 | 0.986 |

The old stretch resize at IoU 0.45 gave 51 predicted / 50 matched
(recall 0.178) before the letterbox fix. **Letterbox alone did not improve
recall on these frames** (46 vs 50 matched); it is kept as a correctness fix
because a 16:9 frame was being squashed into a square. The recall gain comes
from NMS IoU 0.45 -> 0.6, which stops deleting overlapping two-wheelers. The
TrafficCAM candidate adds three more correct boxes with higher precision.
Even the best config finds only 25% of labelled vehicles — detection remains
the bottleneck, not the timing code. Decisions, rejected alternatives and the
verification ladder: `VIDEO_TEST_DECISION_RECORD.md`.

`scripts/run_video_test.py` defaults to IoU 0.6 and exposes `--registry` for
the candidate; `configs/device.yaml` and the canonical registry are unchanged.

## Full TrafficCAM Val Score (2026-12-09, 180 labelled frames)

`scripts/score_registries.py` against `data/trafficcam/images/val` and its YOLO
labels. One-to-one greedy matching at box IoU 0.5, class-agnostic. Queue RMSE
is a proxy only: labels count every visible vehicle, the estimator counts the
queue zone.

| Config | Matched | Recall | Precision | Queue RMSE |
|--------|--------:|-------:|----------:|-----------:|
| finale, IoU 0.45 | 952 | 0.174 | 0.873 | 29.52 |
| finale, IoU 0.6 | 1283 | 0.234 | 0.834 | 27.04 |
| TrafficCAM, IoU 0.45 | 1123 | 0.205 | 0.969 | 29.38 |
| TrafficCAM, IoU 0.6 | 1463 | 0.267 | 0.954 | 27.09 |
| finale, IoU 0.6, 2x2 tiles | 1576 | 0.288 | 0.777 | 24.68 |
| TrafficCAM, IoU 0.6, 2x2 tiles | 1753 | 0.320 | 0.874 | 24.66 |

Tiling adds 5–6 recall points but costs 8–18 precision points and roughly 5x
inference time, so it stays opt-in (`--tiles`). Two-model merge was measured
on 30 frames (0.211 recall / 0.932 precision) — no gain over TrafficCAM alone
at 0.207 / 0.974 — and was **rejected** rather than kept as dead code. The
per-class confidence fix is in but made no measurable difference here.

Recommended default for this footage: TrafficCAM weights at IoU 0.6;
use tiles only when missing vehicles matters more than false ones.

### Mirage VLM probe (2026-12-11, same 180 frames)

Not an ONNX registry — `cactus-compute` 4.3.1, `describe()` with objects only,
boxes mapped from 0–1000 to pixels, contract classes only. The vendor's phone
numbers (74 ms NPU / 107 ms CPU) are not local measurements.

| Config | tp | Recall | Precision | Class accuracy | p50 local |
|--------|---:|-------:|----------:|---------------:|----------:|
| Mirage, IoU 0.5 | 985 | 0.180 | 0.481 | 0.629 | 4970 ms |
| Mirage, IoU 0.6 | 791 | 0.145 | 0.387 | 0.686 | 4970 ms |

It also produced 2202 non-contract objects (trees, fences, road, signs) and
`extract()` agreed with the labelled majority class on only 17.2% of frames.
Gate was +0.05 recall at precision ≥ 0.90 — not met. Rejected; full evidence
in `playground/experiments/mirage/README.md`.

After this probe, `normalize_class` stopped mapping unknown names to `car`.
Unknown names now get an `unknown` bucket and no headway, so these Mirage
numbers describe the old policy and are stamped STALE in the playground.

Playground freshness is now based on a content fingerprint of the canonical
files, not on `git log`. GitHub's shallow PR merge checkout previously made the
validator compare against the synthetic merge commit and fail spuriously.

Security hardening (2026-12-11) added a Bandit medium+ CI gate (clean after
fixing the unsafe `torch.load` and SHA1 cache key), a fail-closed production
profile, authenticated API routes, STMP sender validation, and pinned cosign
trust for field leases. See `VIDEO_TEST_DECISION_RECORD.md`.

## Static-int8 Anchor (2026-10-11, Colab full BMD-45 val — KEEP fp32)

`evals/results/anchor_bmdval_2026-10-11.txt`: v6b recipe (static MinMax-QDQ, backbone
quantized, last-20 `/model.22/*` nodes fp32, 200-frame stratified calib) validated on the
official 10k val via Drive (`notebooks/val_int8_drive.ipynb`, no HF download):

| Model | mAP50 | delta vs fp32 | fps CPU (Colab) |
|---|---|---|---|
| fp32 (canonical) | 0.8469 | — (reproduces the 0.8477 claim within 0.001) | 6.58 |
| int8 v6b | 0.8224 | -0.0245 | 9.39 |

Gate was BMD-Val within -0.02 + int8 >= 4.5fps: speed passes, quality misses by 0.0045
-> **KEEP fp32** (`prefer_int8: false` unchanged in `configs/device.yaml`). First
verified-alive static int8 (all prior static rows were degenerate; dynamic was alive but
~1fps). Remaining gap is calibration coverage, not score collapse.

Cross-dataset (local, 2026-10-11, same 180 TrafficCAM val frames): fp32 **0.4882**
(reproduces the 2026-09-21 0.488 claim) vs int8 v6b **0.4646** (delta -0.0236) —
same ~-0.024 signature as BMD-45 (-0.0245). ITD / IITM-HeTra / IDD: no local
copies, unevaluated (see dataset table in agent handoff 2026-10-11).

## Detector QA Findings (2026-09-21, from the TrafficCAM bring-up)

1. **Dead int8 (critical):** `model-int8.onnx` emits all-zero scores on every
   frame including dense scenes where fp32 peaks at 0.899 — degenerate static
   quantization, not a domain gap. Every pre-2026-09-21 int8 quality claim is
   void (latency rows stand). Low tier now runs fp32 (`prefer_int8: false` in
   `configs/device.yaml` + factory default): measured 5.1–8.2 fps CPU, above
   the 5 fps target and faster than the dead int8's 200ms/frame. No verified
   int8 exists; the train notebook now gates packaging on a non-degeneracy
   assert (max calibration score > 0).
2. **bbox contract violation (critical):** `OnnxDetector` emitted `(x, y, w, h)`
   while `VehicleDetection` promises `(x1, y1, x2, y2)` (and Ultralytics emits
   corners) — the estimator unpacked corners and filtered every real queue
   out (145/180 zero-queues → 15/180 after the fix). Locked by
   `test_detect_emits_xyxy_corners_like_ultralytics`.
3. **NMS threshold (measured, kept):** `_nms` hardcoded 0.45 ignoring the
   constructor's `iou_threshold` — now wired (default unchanged: F1-neutral
   per the matching study above).

## Closed Loop (Phase C lab slice, 2026-09-18)

`scripts/run_closed_loop.py` (frames → detect → estimate → decide → actuate,
mock STMP): 10/10 actuated on rendered test frames in 2.2s; zero-demand holds
position (`0_green`↔`0_yellow`, cycle 74s = 30+30 greens + 5+5 yellow + 2+2
all-red). `--ntcip-ip` aims the same loop at a real controller (hardware
handoff, untested).

Wire-level STMP fix (found by `tests/integration/test_stmp_wire.py`, fixed same
day): OID BER set the continuation bit on the wrong bytes (every OID containing
1206 — i.e. all of them — was malformed), and a full 4-phase SET crashed in
`struct.pack("!B", len)` (~300B of varbinds vs a 1-byte prefix) before anything
reached the wire. Fixed with correct base-128 continuation + BER long-form
lengths. The real adapter had therefore never sent a complete timing plan.
(`_parse_stmp_response` BER decode was subsequently implemented on 2026-10-11 with fail-closed fallback to defaults, verified by loopback wire tests in `tests/integration/test_stmp_wire.py`.)

2026-09-21: first real-footage closed loop — candidate registry on 8 TrafficCAM
val frames: 8/8 actuated (mock STMP), det 6–8 → queue 6–8 → demands [6–8, 0],
cycle breathing 61–66s with demand. Screenshot-flow proven on real pixels.

## Dashboard review (Streamlit UI, 2026-10-21)

Measured, not asserted. Reproduce with `.venv\Scripts\python.exe -m streamlit run
src/adaptive_traffic/ui/app.py --server.port 8503` and the UI design/a11y audit tool.

| Check | Before | After |
|---|---|---|
| UI design heuristic score (Impeccable audit, 10 heuristics, 0–4 each) | 23/40 | **28/40** |
| UI technical audit score (a11y / perf / theming / responsive / integrity) | 10/20 | **16/20** |
| Automated UI findings per view (desktop + mobile) | 8–10 | **0–1** (advisory only) |
| Skipped heading levels | 5 pages | **0** |
| Caption text contrast | 2.3:1 (fail) | **7.24:1** |
| Selected tab label contrast | 3.3:1 (fail) | **4.94:1** |
| Interactive elements without an accessible name | — | **0** |
| Unlabelled / fabricated numbers on screen | 94.2 % "System Accuracy", 42 % prediction, 30 % EVP, US gallons and dollars | **none** (every number tagged MEASURED / ILLUSTRATION / SPEC) |
| Tests | 102 passed | **122 passed, 1 skipped** (13 new: API route truth both ways, India rate + unit guards) |

Pipeline run in the UI (TrafficCAM val frames, 8 photos): 52 cars found, 3/3 actuated,
cancellable, last-run + session history kept. Frame source is parsed from the run output
rather than asserted, because BMD-45 is the training set, not the demo footage.

India rates used by the Impact Metrics page and `/api/v1/analytics/environmental` (all dated 21 Oct 2026, source
`src/adaptive_traffic/config/india_rates.py`, re-exported by `ui/_india.py`): petrol Rs 111.21/L (Mumbai), Rs 102.12 (Delhi),
Rs 111.68 (Bangalore), Rs 101.82 (Surat); diesel Rs 97.83 / 95.20 / 99.56 / 97.95;
1 USD = Rs 94.77; carbon Rs 8,150/t (IISD social cost of carbon for India, 2018);
value of time Rs 100/vehicle-hour (our stated assumption). Quantities remain modelled —
an impact-model-v2 work item (traffic-derived volumes) is DECIDED, not built
(`docs/MASTER_PLAN.md` section 7, row I).

## Deliberate skips (measured, not deferred)

- orjson: scorecards ~6KB, API payloads tiny — D10's "when payloads grow"
  unmet. stdlib json stays; no new dep.
- uvloop: uninstallable on the Windows dev host and no async hot loop exists
  (mock API + sync sim). Deploy-time `uvicorn --loop uvloop` on Linux if a
  profile ever justifies it.
