# Adaptive Traffic Signal Timer — Master Plan

*Status: IN EXECUTION · Created: 2026-08-26 · Last updated: 2026-12-30 (deployment beachhead + city calibration & India resilience roadmap)*

> **Maintenance rule:** this document is updated after EVERY phase completion and every
> decision change. Phase status table in §7 must always reflect reality. Benchmarks live
> in `docs/BENCHMARKS.md`, updated on every `make bench-*` run.

---

## 1. Project Vision

Modernize development of an AI-powered adaptive traffic signal control system using
**loop engineering** (automated verification loops) and **graph engineering**
(knowledge-graph-guided navigation), shifting human effort away from routine work and
toward **India-specific traffic edge cases**: driver discipline (lane adherence,
red-light stop-line behavior relative to camera line-of-sight), weather effects
(monsoon), and heterogeneous intersection geometries (3/4/5-way).

The project must be **device-versatile** — runs on any generation of edge hardware
deployed on Indian traffic signals — and **fast in every measurable axis**.

## 2. Locked Decisions

| # | Topic | Decision | Rationale |
|---|---|---|---|
| D1 | Legacy test runners (`tests/run_tests.py`, `tests/automated_test_runner.py`, `tests/comprehensive_test_framework.py`) | **Hard-delete** (~82KB redundant pytest orchestration) | One canonical verification entry point; git preserves history |
| D2 | Edge-case families | Driver discipline **and** weather together | Both feed queue-estimation error, the core metric |
| D3 | Weather data | Synthetic parametric model calibrated near-real for India; pluggable `WeatherSourcePort` for future IMD API | No real data source available now |
| D4 | "Fastest" targets | Sim throughput **and** detection latency, both measured | Two different bottlenecks, two ladders |
| D5 | Edge device | Unknown/generic → **ONNX Runtime tiering** (CPU-int8 / NPU / TensorRT-fp16); never Orin-specific | Indian ATCS deployments are fragmented: Jetson TX2→Orin NX, RK3588 NPU boxes, legacy x86 IPCs; Bengaluru BATCS runs C-DAC CoSiCoSt on mixed hardware across 165 junctions |
| D6 | Tier-low detection | Interpolation-only queue estimation now; frame-skip + background-subtraction hybrid logged as future upgrade if eval shows queue error above tolerance | Cheap, works on every generation |
| D7 | N-way intersections | Compatibility-graph scheduler; non-conflicting approaches share green; empty approaches skipped entirely; **no pedestrian phase** (added later, after core success) | Uniform 3/4/5/6-way via config; strict sequential rotation preserved as degenerate fallback case |
| D8 | Programming language | Python stays; speed via NumPy vectorization → Numba JIT → (only if proven wall) Rust PyO3 single-kernel extension. No engine rewrite | Polyglot kills dev-loop speed and portability; inference already runs C++/CUDA under ultralytics |
| D9 | Modularity | Ports & adapters contract (§4 Phase 1.5) before any new modules bolt on | Edge-device swap must touch only its adapter + YAML |
| D10 | Monitoring | Keep prometheus-client; phase-boundary histograms; `orjson` when payloads grow | Standard, negligible overhead |
| D11 | Deployment beachhead | Target **Tier-2/Tier-3 fixed-time junctions** and **broken-loop Tier-1 corridors** (`shadow=True` advisory retrofit first); never claim drop-in replacement of working coordinated loop/SCATS Tier-1 ATCS until spillback + corridor wave loops land | Tier-2/3 lacks adaptive control (high gain from fixed→adaptive); Tier-1 ATCS already runs coordinated loop/SCATS plans and camera-only retrofits fail without spillback & loop backup |

## 3. Current-State Findings (verified 2026-08-26)

- Engine hardcodes 4-way phases at `src/adaptive_traffic/core/simulation/engine.py:65`
  (`phase_sequence=["NS_green","NS_yellow","EW_green","EW_yellow"]`) — n-way impossible today
- `core/detection/detector.py`: concrete `VehicleDetector`, imports `ultralytics`+`torch`
  at module top — no port interface
- `core/control/controllers.py`: PASS already has `BaseController` ABC with min/max green
  bounds — correct port pattern to follow
- API/UI layers clean: import only `config.settings`
- Perf tests quarantined (target deleted `Code/YOLO/darkflow` module) — no baseline exists
- `onnxruntime` in pyproject but unused — ready-made portability layer
- India taxonomy seeds exist as docs-only in `.opencode/skill/robustness-eval-patterns/SKILL.md`
  (incidents: autorickshaw_block, cattle_on_road, religious_crowd, political_rally,
  monsoon_flooding) and `queue-estimation-patterns/SKILL.md` (3–4 lane geometry)
- `VehicleType` lacks AUTO (autorickshaw)
- graphify knowledge graph exists at `graphify-out/` (~816 nodes)

## 4. Phase Plan (execution order)

### Phase 0 — Measure *(gates all optimization)* — STATUS: done (2026-08-26)
1. `make bench-sim`: sim steps/sec, fixed RNG seed, standard config
2. `make bench-detect`: detection fps on sample frames (CPU baseline)
3. Rewrite quarantined perf tests against the live engine
4. Record baselines in `docs/BENCHMARKS.md`; every later change re-benches against this
- **Exit criterion:** baseline numbers exist and are reproducible

### Phase 1 — One canonical dev loop — STATUS: done (2026-08-26)
1. Hard-delete the three legacy runners (D1)
2. Makefile targets become the sole interface:
   - `loop-fast` — unit tests only, <30s target
   - `verify` — full suite + lint + type-check
   - `eval` — scenario matrix (Phase 4)
   - `graph-update` — `graphify update .`
   - `bench-sim`, `bench-detect`, `profile-device`
3. pyproject optional extras split: `[cv]` (opencv/ultralytics/torch/onnx),
   `[ui]` (streamlit/altair) — core install excludes heavy deps
4. AGENTS.md updated: make targets are the ONLY verification commands
- **Exit:** `make loop-fast` <30s

### Phase 1.5 — Modularity contract (D9) — STATUS: done (2026-08-26)
1. Extract `core/domain.py`: `Vehicle`, `VehicleType`(+#`AUTO`), `Lane`, `Intersection`,
   `Direction`, `DetectionResult`, `TrafficState`, `SignalTiming`
2. `DetectorPort` ABC (`detect(frame)->DetectionResult`) + adapters:
   - `UltralyticsDetector` (dev machines)
   - `OnnxDetector` (CPU/NPU int8 — any generation)
   - `TensorRTDetector` (Jetson fp16; engine built+cached on-device under
     `models/trt_cache/` keyed by device+model hash)
   Heavy imports lazy, inside adapters only.
3. `WeatherSourcePort` ABC: `SyntheticWeatherSource` default; IMD-API adapter later
   with zero downstream changes
4. Controllers unchanged (`BaseController` stands); scheduler lands as new implementation
5. Dependency rule documented in AGENTS.md: `domain ← ports ← adapters`;
   thin API routes (`ports`/`adapters`/`config`/`analytics`) and lazy UI seams. graphify flags violations post-refactor
- **Exit:** torch importable nowhere except detection adapters; all tests green

### Phase 2 — India edge-case layer (D2, D3) — STATUS: done (2026-08-26)
1. `core/simulation/behavior.py`:
   - `DisciplineProfile` per vehicle class: red-light violation probability,
     stop-line encroachment distance (meters past stop line → camera line-of-sight
     undercount), lateral lane-drift probability (bike filtering), wrong-side entry probability
   - Presets: `disciplined`, `typical_urban` (default), `aggressive_metro`
   - Hooks: violation sampled at signal transition in `_update_signals`;
     encroachment offsets vehicle position past stop line; drift reassigns `Vehicle.lane`
2. `core/simulation/weather.py`: states clear / light_rain / heavy_monsoon /
   waterlogged → per-state speed multiplier curve, YOLO confidence-degradation factor
   (simulates missed detections), lane-capacity reduction (waterlogged lanes unusable).
   Parameter values bounded by published Indian traffic-study ranges, sources cited inline
- **Exit:** encroached/rain-affected vehicles measurably distort queue estimates vs
  clear+disciplined run

### Phase 3 — Topology-generic N-way scheduler (D7) — STATUS: done (2026-08-26)
1. Refactor `Intersection` to approach-set model (no hardcoded NS/EW)
2. Per-intersection config YAML: approach list + **compatibility matrix**
   (edge = may be green simultaneously)
3. Scheduler: per-approach demand from queue estimates → pick max-compatible group by
   demand → serve one optimal green (queue-derived, min/max bounded) → mark serviced →
   repeat until none left → new cycle. Empty approaches skipped. Zero compatibility
   edges ⇒ strict sequential rotation (fallback)
4. Works for 3/4/5-way via config alone
- **Exit:** same scheduler runs all three geometries in tests

### Phase 4 — Eval matrix — STATUS: done (2026-08-26)
1. `evals/runner.py` + scenario YAMLs in `configs/evals/`
2. Dimensions: geometry {3,4,5-way} × discipline preset {3} × weather {4} ×
   incident type (taxonomy incl. India-specific) × hardware tier {low, mid-high
   simulated via degraded confidence/latency}
3. Each run: adaptive controller vs fixed-time baseline (cached per config hash).
   Metrics: avg waiting time, throughput, **queue-estimation error during
   encroachment/rain/tier-low**
4. Output: scorecard JSON (`orjson`) + console table; regression flag vs previous run
5. Scenarios run multiprocess-parallel
6. Includes `sensor_failure` degradation → last-known-good timing-plan fallback test
- **Exit:** `make eval` end-to-end; scorecard reproducible

### Phase 5 — Speed (D4, D8) — every axis, benchmark-gated ladder — STATUS: done (2026-09-18)
1. **Sim kernel ladder:** NumPy vectorize `_update_vehicles`/car-following → re-bench →
   `numba @njit` remaining hot paths → re-bench → Rust PyO3 single-kernel extension
   ONLY if still wall-bound. Target ≥500 steps/s or documented plateau
2. **Detection:** single PyTorch→ONNX export; int8 quantization calibrated on Indian
   footage frames; provider chosen by `configs/device.yaml`; MJPEG quality/resize tuning
   before any streaming framework change
3. **Pipeline:** uvloop; capture thread → ring buffer (drop-oldest) → detector →
   estimator decoupled by queues; lazy heavy imports (from 1.5)
4. **Monitoring:** Prometheus histograms at phase boundaries
   detect→estimate→decide→actuate; `orjson` payloads when large
- **Exit:** each rung's keep/discard decided by bench delta, recorded in BENCHMARKS.md

### Phase 6 — Graph wiring & documentation — STATUS: done (2026-09-03)
1. AGENTS.md workflow habits: verify via make targets; trace failures via
   `graphify query "<error>"`; `graphify update .` after refactors
2. `docs/device-tiers.md`: tier definitions + supported device matrix
   (TX2/Xavier/Orin family, RK3588-class, x86 IPC, generic ARM)
3. Future-upgrade log: tier-low hybrid detector trigger = eval queue-error breach

### Phase T — GPU training pipeline (train-on-GPU → deploy-anywhere) — STATUS: done (finale 2026-09-13)
Locked: annotated data will be provided by authorities · 6-class schema now, extend later
(flagged) · free Colab T4 tier (yolov8n-first strategy).

1. PASS `docs/DATASET_SPEC.md` v1: YOLO-format contract, 6 classes (car, motorcycle,
   bus, truck, bicycle, auto), junction×day split hygiene, capture-metadata request,
   calibration coverage rules. Class schema PROVISIONAL FLAG documented.
2. PASS `scripts/prepare_dataset.py`: YOLO + COCO-JSON converters, contract validator
   (`--check`), calibration sampler (`--make-calibration`). Dry-run passed on mock data.
3. PASS `notebooks/train_india_yolo.ipynb`: Colab notebook (20 cells) — validate → train
   yolov8n @70ep (T4-session sized; yolov8s optional second session, commented) →
   per-class mAP50 (auto highlighted) → ONNX export opset17 → int8 static quantization
   with dynamic fallback → registry packaging (`models/registry/india-yolov8{n,s}/`
   model.onnx + model-int8.onnx + metadata.json) → zip back to Drive.
4. PASS `OnnxDetector` completed: loads registry models via metadata.json (class list,
   imgsz, layout read from metadata, never hardcoded); fp32+int8 decode layouts;
   provider auto-pick CUDA→CPU; wired into `DetectorPort.create`.
5. PASS `configs/device.yaml`: tiers low/mid/high mapped to registry artifacts;
   high-tier TensorRT adapter still pending Phase 5 (falls back to ONNX).
6. PAUSED - When footage arrives: convert → `--check` → upload to Drive → Run all in Colab →
   drop registry zip into repo → rerun eval matrix.

### Phase C-cal — City Calibration & Wiring Fix *(unblocks city-profile claims)* — STATUS: done (2026-12-30)
Closes audit findings where `CityProfile` presets were partially decorative or crashed when stepped end-to-end:
1. `core/simulation/engine.py`: populate `_speed_compliance` under `if city_profile:`; sample vehicle types from `city_profile.vehicle_mix`; propagate `city_profile.signal_bounds` (`yellow`, `all_red`) into intersection timing; enforce `weather.usable_lane_fraction` in lane drift/capacity and model `wrong_side` friction impact.
2. `core/simulation/behavior.py`: preserve per-preset `DISCIPLINE_PRESETS` probabilities (RLV, encroachment, drift, wrong-side, speed compliance) inside `BehaviorEngine._profile()` instead of scaling `typical_urban`.
3. `core/closed_loop.py`: read `yellow_s`/`all_red_s` defaults from `sim.city_profile.signal_bounds` when omitted; keep `inject_estimate` vehicle positions inside `< 50 m` queue-zone bounds across large queues/multi-lane geometries.
4. `configs/city_profiles/*.json` + `evals/runner.py`: populate calibrated `discharge_headways` and `cycle_budget_s` per city profile, and thread `city_profile` scenarios through `make eval`.

### Phase F-India — India Real-World Control & Edge Resilience — STATUS: pending
Addresses deployment blockers for Indian Tier-2/3 and broken-loop Tier-1 corridors (D11):
1. **Parallel-lane & 2-wheeler filtering green policy:** discharge policy that accounts for multi-lane parallel discharge and 2-wheeler saturation flow instead of serial class sums across 3–4 lanes.
2. **Downstream exit-spillback guard:** hold or cap green extension when downstream exit links/boxes are congested (gridlock protection).
3. **Confidence-aware fallback (loop-less junctions):** degrade safely to time-of-day / max-recall bounds when monsoon rain, night glare, or occlusion drops detector recall below threshold.
4. **India class completeness & residual self-calibration:** non-zero headway coverage for e-rickshaw / tempo / LCV instead of `unknown -> 0.0s`, plus closed-loop residual-queue EMA calibration per city.
5. **Local municipal cabinet adapter:** relay/serial/PLC interface adapter alongside NTCIP 1202 STMP.

## 5. Success Criteria (overall)

- [x] `make loop-fast` <30s; single verification interface
- [x] Eval matrix covers geometry × discipline × weather × incident × tier, reproducible
- [x] Queue error demonstrably distorted by edge cases (proves the layer bites)
- [x] Sim ≥500 steps/s OR plateau documented with ladder evidence
- [x] Same codebase serves CPU-only box → Jetson via `device.yaml` alone
- [x] N-way scheduler handles 3/4/5-way from config
- [x] graphify current; AGENTS.md enforces loop/graph habits
- [x] City-calibrated profiles (`mumbai`, `delhi`, `bangalore`, `tier2_default`) wired end-to-end across sim, closed-loop, and `make eval`
- [ ] India field control & resilience gates (parallel discharge, spillback guard, camera confidence fallback, residual calibration, local cabinet adapter)

## 6. Out of Scope (explicitly deferred)

Pedestrian phases · real IMD weather ingestion (interface reserved) · MARL
multi-intersection coordination (beyond offset coordination slot) · Rust rewrite beyond a proven-hot kernel ·
tier-low hybrid detector (until triggered).

## 7. Phase Status Board

> **Orca autobuild mirror:** `checkpoints/*.done` + `orca-pipeline.yaml` are the durable source; this table mirrors them for humans. `scripts/resume.ps1` reads both. On every phase gate, the pipeline does `git commit && touch checkpoints/phaseN.done && scripts/auto-graph.ps1` and updates this row.

| Phase | Status | Completed On | Checkpoint File | Notes |
|-------|--------|--------------|-----------------|-------|
| 0 Measure | PASS done | 2026-08-26 | `checkpoints/phase0.done` | sim 28,503 steps/s (57× target); loop-fast 7.4s; BENCHMARKS.md created |
| 1 Dev loop | PASS done | 2026-08-26 | `checkpoints/phase1.done` | 3 runners deleted; loop-fast/verify/eval/bench-sim/graph-update targets; [cv]/[ui] extras split |
| 1.5 Modularity | PASS done | 2026-08-26 | — (sub-phase, no ck) | core/domain.py (+AUTO, diagonal Directions); DetectorPort + Ultralytics/Onnx adapters; torch confined to adapters |
| 2 Edge cases | PASS done | 2026-08-26 | `checkpoints/phase2.done` | behavior.py (3 India presets, per-class overrides) + weather.py (4 states) integrated into engine |
| 3 N-way scheduler | PASS done | 2026-08-26 | — (sub-phase, no ck) | compatibility-graph groups; adaptive max-demand vs fixed round-robin; verified 3/4/5-way |
| 4 Eval matrix | PASS done | 2026-08-26 | `checkpoints/phase3.done` | evals/runner.py + configs/evals/scenarios.yaml; 11 scenarios ×2 modes in 22.4s; regression flagging live |
| 5 Speed | PASS done | 2026-09-18 | `checkpoints/phase5.done` | vectorization deferred (57× target); Steps 0–3: hygiene, -final refs, histograms+/metrics, staged pipeline. TRT rung: TensorRTDetector via ORT TRT-EP (fp16 + engine cache, fail-closed fallback) — code-complete, on-device latency validation pending Jetson hardware. |
| 6 Graph/docs | PASS done | 2026-09-03 | `checkpoints/phase6.done` | device-tiers.md added; AGENTS.md verification+dependency rules live |
| T Training pipeline | PASS done (finale) | 2026-09-13 | — | **Finale 5-ep joint polish from loop-8 best.pt:** 8-loop chain 0.7949→0.8293 → finale 0.8477 full-10k val (+0.0184, 6-class bicycle 0.6859); low-tier now india-yolov8n-final (fp32 5.1–8.2 fps; static-int8 voided 2026-09-21, see Detector QA in BENCHMARKS.md). Earlier Option A pilot (HeTra mAP50 0.9816) superseded — finale is canonical. Real-data follow-ups: TrafficCAM candidate 0.635 (+30% over finale 0.488 on TrafficCAM val, staged local-only), ITD-X teacher 0.680, pseudo-label pool shipped. |
| **Orca Autobuild** | PASS wired | 2026-09-02 | `checkpoints/*.done` | `orca-pipeline.yaml` 5 phases + `scripts/resume.ps1` power-cut resume + `scripts/auto-graph.ps1` + `scripts/install-orca-startup.ps1` + single `.graph-mem` brain + `vault/` Obsidian mirror + freelm 6-pool `.env` — see `~/.agent/plans/orca-autobuild-plan.md` |
| P Policy ports | PASS done | 2026-09-21 | — | `core/control/policies.py` (Headway/Green/Order/Cap ports + Emergency/Manual priority + MARL slot); per-class weighted greens, clockwise default, demand-share cap, route-scoped manual-suppresses-EVP; `QueueEstimate.by_class`; engine delegates with legacy one flag away; 10 new unit tests; verify 92 passed; eval 11/11 wins (4 order-cost regressions documented in BENCHMARKS.md) |
| U Dashboard truth + design | PASS done | 2026-10-21 | — | Streamlit UI (6 pages/9 tabs) reworked: every block carries a MEASURED/ILLUSTRATION/SPEC chip; fabricated numbers removed (94.2 % "System Accuracy", 42 % prediction, 30 % EVP, stacked bar charts, 100x-inflated cars figure); Live Demo split into simulated junction + real pipeline (threaded, cancellable, last-run status + history); Settings Configuration tab feeds the real run; API tab lists all 35 served routes (no auth claim, drift-tested both ways); `.streamlit/config.toml` theme, WCAG-AA contrast, heading hierarchy, zero emoji; **India-native units and dated rates** (per-city petrol/diesel, USD/INR 94.77, carbon Rs 8,150/t IISD, time value Rs 100/veh-h assumed); immutable route+rate tests (122 passed, 1 skipped). UI design/a11y audit 23/40 -> 25/40 -> **28/40**, findings 8-10 -> 0-1. Screenshots in `sgp-ppt-handoff/ui-screens/`. |
| I Impact model v2 | DECIDED, not built | — | — | Replace the per-intersection volume constants in `ui/_india.py` with a traffic-derived model (vehicles/day → litres, CO2, hours) so every projected number follows the city inputs instead of a scale factor. Rates stay live: petrol/diesel per city (mumbai/delhi/bangalore/surat), 1 USD = ₹94.77, carbon ₹8,150/t (IISD social cost, 2018), value of time ₹100/veh-h (stated assumption). Tracked in `ui/_india.py` (`VOLUME_SOURCE`) and the Impact Metrics methodology note. |
| CI/CD alignment | PASS wired | 2026-11-29 | — | CI runs the full pytest suite (133 passed, 1 skipped locally; performance + security included) instead of loop-fast only; Docker image installs `[prod,ui,cv]` and gets a runtime import smoke step; CD production dispatch no longer blocked by a skipped staging job and has `contents: write` for releases; lint scope covers UI; pre-commit lint revs pinned to `requirements-lint.txt`; `make ci` delegates to canonical gates; branch protection requires 4 checks including Docker Build; README badge points to the moved repo. |
| V Detection recall pass | PASS done | 2026-12-09 | — | Measured 6 BLR flyover frames / 281 labelled vehicles: NMS IoU 0.45→0.6 lifts matched boxes 46→67 (recall 0.164→0.238, precision 0.958→0.971); TrafficCAM candidate at 0.6 reaches 70 matched, precision 0.986. ONNX adapter now letterboxes to 640 instead of stretching (correctness fix, not a recall win alone); `DetectorPort.create` now passes `iou_threshold` through for ONNX. `run_video_test.py --iou` defaults to 0.6 and `--registry` selects the local candidate; UI exposes both and the report records them. BENCHMARKS.md updated. Canonical registry and device.yaml unchanged. Full decision record: `VIDEO_TEST_DECISION_RECORD.md`. |
| V Playground fingerprint fix | PASS done | 2026-12-11 | — | Validator now uses a deterministic content fingerprint of canonical files (line-ending normalised), not `git log` history. Fixes spurious CI failure in shallow PR merge checkouts; experiments carry `baseline_fingerprint` and render as FRESH/STALE/UNKNOWN without failing CI when merely stale. |
| V Modularity fixes | PASS done | 2026-12-11 | — | Generic backend loader (`adapters_<backend>.create_detector`, allowlisted importlib), `configs/classes.yaml` single source for names/headways/aliases/colours, `unknown` bucket with no invented headway (and fixed `model_path` typo), UI model choices discovered from registry metadata, path-driven ensemble. New backend = adapter file + device.yaml entry. Full suite 221 passed; add-class swap modularity targeted from 62 toward 75+. |
| V Security hardening | PASS done | 2026-12-11 | — | Fail-closed production profile (secrets/CORS/SNMPv3/lease trust), authenticated API routes with constant-time key check, bounded timing and image inputs with rate limiting, STMP sender validation with bounded invalid replies, timezone-safe lease expiry, `weights_only=True` torch load, Bandit medium+ CI gate, Dependabot + CodeQL, `.dockerignore`, required Compose passwords with localhost-bound data services, broken `scripts/run_production.py` removed. 234 tests pass. Residual: STMP/J2735 still need network segmentation; see decision record. |
| V Playground framework | PASS done | 2026-12-11 | — | Top-level `playground/`: generated system snapshot, manifest-driven experiments, shared versioned matcher and alias table, row schema, render/validate tools, template for new approaches. Mirage moved in with results, decision and local-only raw evidence. `make playground-refresh`/`make playground-check`, pre-commit hook and CI check wired. Production code never imports playground. Full suite 209 passed. |
| V Mirage A/B probe | PASS rejected | 2026-12-11 | — | Cactus Mirage `describe()` + `extract()` on all 180 labelled TrafficCAM frames. describe IoU0.5 recall 0.180 / precision 0.481 / class accuracy 0.629; 2202 non-contract objects; local p50 4970 ms. extract agreed with majority label on 17.2% of frames. Gate (+0.05 recall at precision ≥0.90) not met; canonical registry unchanged; no dependency added to pyproject. Evidence: `playground/experiments/mirage/README.md`. |
| V Screen UX pass | PASS done | 2026-12-10 | — | Research-based redesign of Video Test: Present/Operator segmented control, advanced settings in Operator layer only, horizontal wrapping run bar, bordered KPI cards with deltas/sparklines, progress + skeleton, class legend and picture-zone overlay on the frame, phase names and approved-plan band in the cycle strip, green-time derivation, frame-details dialog via dataframe row selection, last-five-run history. Browser-verified at 1422 px and 1000 px. Full suite 203 passed. Decision record: `VIDEO_TEST_DECISION_RECORD.md`. |
| V Detection improvement pass | PASS done | 2026-12-09 | — | 180-frame scoring harness (`scripts/score_registries.py` + `scripts/detection_score.py`): TrafficCAM weights at IoU 0.6 reach recall 0.267 / precision 0.954; opt-in 2x2 tiling reaches 0.320 / 0.874 but costs ~5x time; two-model merge measured and rejected (0.211 / 0.932 vs 0.207 / 0.974). Per-class confidence floor fixed; letterbox kept as correctness fix. Video Test exposes tiles, second model and YOLO label folder; report shows detection recall. Full suite 201 passed. Decision record: `VIDEO_TEST_DECISION_RECORD.md`. |
| V Video test screen | PASS done | 2026-12-09 | — | One-command video test (`scripts/run_video_test.py`) streams `frames.jsonl` + `latest.jpg` per frame, then writes `summary.json` + `report.md`; Streamlit `Video Test` page (`ui/views/video_test.py`, `ui/_cycle.py`) shows camera view, cycle strip (widths = real green/yellow/all-red, ghosted when held), See/Count/Signal rail, Present/Operator modes, downloads; shadow verdict only with hand-count CSV, otherwise "not checked". `run_frame` now records `decide` ms. 5 new unit tests; loop-fast 184 passed; headless AppTest clean. Sample clip built from existing BLR trafficcam frames at `data/video_inputs/sample_trafficcam.mp4`. No new algorithms or controller writes (mock STMP only). Full decision record: `VIDEO_TEST_DECISION_RECORD.md`. |
| F Field-readiness (safety/shadow) | IN PROGRESS | 2026-12-08 | — | Phase 1: fail-closed `ActuationGate` (envelope, change-only writes, read-back revert; blind feed holds). Phase 2: SNMP loop/radar presence agreement in field mode, class-ID mapping aligned to registry metadata, `--calibration` required in field mode. Phase 3: `run_shadow.py` + `core/shadow.py` promotion gate (non-blind, hand-count RMSE ≤ 0.5, no starved approach); `footage.read_gt_csv` fixed for dotted timestamp names. 148 unit/integration tests pass. Phase 4: operator `AuthorityLease` (single junction, approved hours, write budget, shadow-candidate activation, instant revoke + hand-back), wired into `run_video_loop.py --lease`; 157 unit/integration tests pass. Phase 5: `training_gate.py` refuses T4 spend without measured evidence; `CorridorOffsetCoordination` (link travel times -> progressive offsets, mod cycle) wired into engine + STMP cycle config. 167 unit/integration tests pass. Field hardening: production API key + direct-timing lockout, RTSP userinfo redaction, SNMP fail-closed (no fabricated loops), STMP reply validation + no default plan, lease requires signed/candidate shadow report, model SHA-256 pin, ROI miss ratio. 179 full-suite tests pass. Field hardening continued: SNMPv3 USM (pysnmp 7), cosign bundle verification seam, FastAPI >=0.165 native body limits, actuation outcome metrics, per-request adapter dependencies; 179 unit/integration tests pass on the feature branch. Remaining: real cosign/OIDC signing, network firewall on field box (see docs/FIELD_RUNBOOK.md), GitHub ruleset PR merge, geometry-derived clearance/pedestrian phase, BSM agreement/SCMS certification, real hand-count + controller hardware validation, actual T4 fine-tune (blocked on site footage). |
| G GPU CLI (agent Colab training) | PASS done | 2026-12-17 | — | `scripts/gpu.py` headless Colab T4 CLI (doctor/smoke/train/status/inspect/logs/usage/checkpoint/stop/promote) behind a `ColabBackend` port: detached jobs with heartbeat ledgers, session kept on failure for salvage, upload retries, T4→L4 provision fallback, multi-account ADC fallback. Second account (gpu2) proven 2026-12-14: ADC scopes incl. `userinfo.email` + quota project with Colaboratory API enabled (both Colab APIs OK; `colab` CLI 0.8.1 confirmed latest). Live-verified end-to-end (smoke, mini-train, tiny real-training pipeline). Runner hardening from live failures: cleanup-cell-first, bare-string auto-quote, UTF-8 child output, paren-scan neutralize. Notebook prep purges the whole HF hub cache per folder (finale + loop). Full finale retrain on gpu2 started 2026-12-14 and was stopped incomplete — no new weights; canonical Sept finale stands. 32 GPU CLI tests; full suite 272 passed. See `docs/GPU_CLI.md`. |
| C-cal City calibration & wiring | PASS done | 2026-12-30 | — | Fixed `_speed_compliance` under `city_profile`, `vehicle_mix` sampling, `yellow`/`all_red` bounds, `usable_lane_fraction`, `wrong_side` friction in `engine.py`; preserved `DISCIPLINE_PRESETS` in `behavior.py`; resolved city `yellow`/`all_red` bounds + bounded `inject_estimate` <50m in `closed_loop.py`; calibrated per-city `discharge_headways`/`cycle_budget_s`; threaded `city_profile` through `evals/runner.py` (`configs/evals/city_scenarios.yaml`, 15/15 adaptive wins in `scorecard_1798620586.json`, `dec95_a` ≤0.12ms); 9 regression tests in `test_city_calibration.py`. |
| F-India Real-world control & resilience | DECIDED, not built | — | — | Tier-2/3 beachhead (D11): parallel-lane + 2-wheeler filtering green policy, downstream spillback guard, loop-less weather/night confidence fallback, e-rickshaw/tempo/LCV headway completeness + residual EMA calibration, local municipal cabinet relay/serial adapter. |
| D-demo Interactive N-way demo | IN REVIEW (`fix/demo-live-timing-ceiling`) | — | — | `docs/index.html` upgraded with 3–8-way polygons, city bounds selector, heavy-N split, live `detectArm` + LHT free-left turns, `_maybe_preempt`, `Argmax`/starvation order, `SafetyEnvelope` gate, 2-column cockpit, HiDPI ceiling chart (`#ceilingChart`), and time-series chart (`#historyChart`). Pushed to `origin/fix/demo-live-timing-ceiling` (`edf9d8e`); pending PR merge to `main`. |

## 8. Change Log

| Date | Change |
|------|--------|
| 2027-01-02 | **Adjustment Segment 4C (CI formatting, Bandit & full verification):** formatted `ui/views/live_demo.py` with `black`/`isort` so all CI `LINT_PATHS`, `flake8` (`0` errors), `bandit`, `playground/tools/validate.py`, `docker compose config`, full `pytest -q`, and `graphify update .` pass cleanly across Items 1–4. |
| 2027-01-02 | **Adjustment Segment 4B (eval scorecard hygiene):** pruned 16 unreferenced intermediate `scorecard_*.json` files in `evals/results/`, retaining only the 5 milestone/canonical scorecards (`1789972903`, `1790419766`, `1792164898`, `1798620586`, `1798623655`). |
| 2027-01-02 | **Adjustment Segment 4A (`.gitignore` cleanup):** ignored local `.ogcode/` session state and local-only `playground/experiments/control-ladder/` while keeping `playground/tools/validate.py` green. |
| 2027-01-02 | **Adjustment Segment 3C (jargon cleanup, metric glossary & `.agents/rules/agent.md`):** replaced unrelated Jetro boilerplate in `.agents/rules/agent.md` with project pointers, added explicit `queue_error` vs `queue RMSE` and class/headway terminology definitions to `TESTING_DOCUMENTATION.md`, clarified UI audit wording and `india_rates.py` source in `BENCHMARKS.md`/`MASTER_PLAN.md`, and verified full suite + playground + `graphify update .`. |
| 2027-01-02 | **Adjustment Segment 3B (page counts, live gates & Surat framing):** updated dashboard page count (`6` → `7` pages) across `README.md`, `AGENTS.md`, `MEMORY.md`, and `SETUP_GUIDE.md`; replaced mutable test-count prose with live `make verify` (`0` skipped) gates; pointed `ui/_facts.py` and `README.md` at the reproducible 15-scene city scorecard (`scorecard_1798623655.json`) while labeling `scorecard_1790419766.json` as historical Surat-only evidence in `comparison.py` and `SETUP_GUIDE.md`. |
| 2027-01-02 | **Adjustment Segment 3A (doc consistency & Current Truth summary):** removed duplicated table rows in `docs/device-tiers.md`, synced `MASTER_PLAN.md` §4 phase statuses with §7 (`done`), added a Current Truth summary + fixed `/api/v1/metrics` and STMP GET parser note in `docs/BENCHMARKS.md`, and fixed `"5-lesson polish"` → `"5-epoch polish"` in `ui/_facts.py`. |
| 2026-12-30 | **Adjustment Segment 2C (thin-API rule, `.env.example`, `review_brief.py`):** aligned `AGENTS.md`, `ARCHITECTURE.md`, and `README.md` with the actual thin-API/lazy-UI architecture (removed nonexistent `services/` and missing `development/staging/production.yaml` claims), aligned `.env.example` `CONTROLLER_TYPE=fixed`, added `"city"` field to `evals/runner.py`, updated `scripts/review_brief.py` + regenerated `docs/REVIEW_BRIEF.md` (15/15 wins from `scorecard_1798623655.json`), and verified 294 unit/integration tests. |
| 2026-12-30 | **Adjustment Segment 2B (dead legacy UI & `RobustnessEvaluator` fixes):** deleted dead `src/ui/`, escaped sidebar badge HTML + updated `ui/app.py` footer links to `Bobbymkr/Traffic-Signal-Project`, fixed `RobustnessEvaluator` (`adaptive_scheduling=False`, `city_profile` propagation, `{i}_yellow`/`{i}_all_red` keys, `WeatherModel.set_confidence_scale` + `WeatherState` coercion), and added `test_robustness_eval.py` (294 unit/integration tests pass, `flake8` = 0). |
| 2026-12-30 | **Adjustment Segment 2A (single config root & unified city-profile loader):** consolidated `config/city_profiles/*.json` into `configs/city_profiles/` (removing `config/` and obsolete Docker mounts), unified `city_profile.get_city_profile`/`list_city_profiles` to delegate to the JSON-backed `city_profiles` registry, fixed `test_ui_india_costs.py` to scan `configs/city_profiles/*.json`, and verified 292 unit/integration tests + `flake8` (0). |
| 2026-12-30 | **Adjustment Segment 1D (containers & production boot):** updated `configs/docker/Dockerfile` (`--workers 1`, `COPY config/ ./config/`), wired required fail-closed production env vars + valid `configs/docker/monitoring/prometheus.yml` into `docker-compose.yml`, fixed `nginx.conf` upstream (`traffic-api:8000`) and invalid directives, fixed `scripts/deploy.sh` build/compose/health paths and `trap`, and added `test_production_boot.py` (`298 passed`, `docker compose config` clean). |
| 2026-12-30 | **Adjustment Segment 1C (`Makefile` & lint gate alignment):** updated `Makefile` `verify` and `lint` to pass `--max-line-length=100 --extend-ignore=E203,W503` (matching `pyproject.toml`), resolved all 22 `E402`/`E501` issues in `src/adaptive_traffic/` (`flake8` count = `0`), removed `.venv/` deletion from `clean-cache`, deduplicated `.PHONY`/`bench-detection`, and dropped dead `mkdocs` targets. |
| 2026-12-30 | **Adjustment Segment 1B (API truth & Indian units):** extracted `config/india_rates.py` as single rate source for UI and API; replaced USD/gallon mock output in `analytics.py` (`/environmental`, `/metrics`, `/performance`) with Indian units + explicit `source: "illustration"`/`"ingested"` tags; synced `ui/views/advanced.py` auth notice (`X-API-Key` in production) and fixed `POST /signals/1/timing` snippet to `SignalTimingUpdate`. Added 4 API tests (`test_analytics_api.py`, 289 unit/integration tests pass). |
| 2026-12-30 | **Adjustment Segment 1A (clearance & EVP safety):** enforced `{i}_all_red` execution in `TrafficSimulation` (`all_red` sets all lanes red), forced EVP preempt in `closed_loop.decide()` through `yellow -> all_red` clearance, skipped empty-intersection yellow/all-red flashes when all demands are zero, and guarded `_maybe_preempt` with the efficiency floor + `>= 2` vehicle margin. 285 unit/integration tests pass; `evals/runner.py` 15/15 adaptive wins (`scorecard_1798622584.json`, +5.4%…+80.5%, `dec95_a` ≤0.10ms). |
| 2026-12-30 | Updated Master Plan roadmap: added Locked Decision D11 (Tier-2/3 fixed-time + broken-loop Tier-1 beachhead), Phase C-cal (city calibration & wiring fixes), Phase F-India (parallel discharge, spillback guard, confidence fallback, missing India classes + EMA auto-tuning, local cabinet adapter), synced §5 success criteria, cleaned §7 table, and recorded interactive N-way demo (`fix/demo-live-timing-ceiling`). |
| 2026-12-17 | Docs/README closure for the GPU CLI work: merged origin/main dependabot stack into `feat/gpu-cli-colab`; README synced (Python 3.11+, agent training path, emergency-priority qualifier, int8/flyover wording, scorecard pins); status board + architecture code map updated; offline-only gitignore guard for presentation material. Full suite 272 passed. |
| 2026-12-14 | GPU CLI landed on `feat/gpu-cli-colab`: `scripts/gpu.py` + `docs/GPU_CLI.md` + 32 tests; live-verified on Tesla T4 (smoke/mini/tiny pipelines); gpu2 ADC account + quota project proven; finale/loop notebook cache purges; `requires-python` floor fixed to 3.11. Finale-v2 retrain started on gpu2, stopped incomplete by decision (no new weights). |
| 2026-12-09 | Field-hardening continuation: main PR ruleset (strict checks, no bypass), field containment runbook, SNMPv3 USM via pysnmp 7, cosign verification seam, FastAPI native body limits, actuation SLO metric, per-request adapters. 179 unit/integration tests pass. |
| 2026-12-09 | Field-hardening pass: production timing/SPAT API lockout + API key, RTSP credential redaction, SNMP/STMP fail-closed paths, lease integrity check, model hash pin, ROI miss ratio, single API worker. 179 full-suite tests pass; no live controller touched. |
| 2026-12-08 | Field-readiness slice: fail-closed actuation gate, loop/radar presence agreement, class-mapping fix, shadow-mode runner + promotion gate, dotted-name hand-count CSV fix, operator authority lease with instant revoke, T4 training gate, corridor offset coordination. 167 unit/integration tests pass; no live controller or GPU training touched. |
| 2026-11-29 | CI/CD gap pass: full-suite gate in CI, Docker runtime extras + image smoke, CD dispatch/release fixes, wider lint scope, pre-commit toolchain alignment, 4 required status checks, README badge/security wording, status board current count. |
| 2026-10-24 | Film published (Phase 0): the existing 15m40 / 37-chapter evidence film is public as GitHub Release `film-v1` (HyperFrames primary cut + dark alternate). Added `docs/FILM.md` (chapter guide, claim limits, evidence links), README watch block and `docs/media/` poster/GIF/stills. Evidence bundle copied to `docs/film/` because `artifacts/` stays gitignored. No new video, no claim changes; 14 Oct evidence review remains the reference tree. |
| 2026-10-21 | Dashboard truth + design pass (row U) and India-native impact model (row I): every UI number tagged MEASURED/ILLUSTRATION/SPEC, fabricated numbers and stacked charts removed, Live Demo split (simulated junction vs real pipeline, threaded + cancellable + run history), Settings Configuration wired to the real run, API table locked to the 35 served routes both ways, `.streamlit/config.toml` theme + WCAG-AA contrast, litres/rupees/tonnes with dated per-city rates in `ui/_india.py`, 13 new tests (122 passed, 1 skipped). UI design/a11y audit 23 → 25 → 28/40; findings 8-10 → 0-1. Docs updated: SETUP_GUIDE, README, ARCHITECTURE, TESTING_DOCUMENTATION, AGENTS, MEMORY, sgp-ppt-handoff. |
| 2026-08-26 | Initial plan committed; execution started |
| 2026-08-26 | Phases 0–4 complete. Key results: eval matrix shows adaptive wins +76.5% wait reduction on 5-way, +31% on 3-way; queue_error gradient 0.00→0.88 across weather/discipline axes. Direction enum extended with diagonal legs for 5/6-way. VehicleType AUTO added. Legacy runners hard-deleted. |
| 2026-08-26 | Phase T built data-ready: DATASET_SPEC v1 (classes provisional — extend for tempos/e-rickshaws when confirmed), prepare_dataset.py dry-run passed on mock dataset, Colab notebook validated, OnnxDetector completed + device.yaml tiers wired. onnxruntime installed to venv. |
| 2026-09-03 | Phase 6 complete: device-tiers.md added; tensorrt→onnx fallback in DetectorPort; profile_device.py + bench_detect.py created; make bench-detect target added; loop-fast 7.4s PASS |
| 2026-09-04 | Phase T unblocked via HF IITM-HeTra_v2 (Option A pilot): convert_voc (recursive splits, BOM-tolerant, image index) + 8 regression tests; Colab yolov8n mAP50 0.9816/auto 0.9744 → models/registry/india-yolov8n/; eval matrix rerun clean (17.8s); bench-detect first real row; fixed ONNX export transpose + bench_detect len bugs; data.yaml now absolute-path with val→test fallback. |
| 2026-09-05 | Source switch to official iisc-aim/BMD-45 (CC-BY-4.0, commercial OK; 153 GB PNGs): notebook rewired to chunked PNG→JPG transcode pipeline (peak ~35 GB) + official 10k-image val split (no synthetic split); Option B merge covers 13/14 classes (Other dropped); pipeline dry-run green. Old kalyan1729 copy superseded. |
| 2026-09-10 | 8-loop cumulative chain complete (train_bmd_loop.ipynb): 0.7949→0.8293 overall on fixed official-val anchor, all 6 classes monotonic-or-flat, bicycle 0.56→0.66, zero forgetting; winner registry india-yolov8n-bmd/ extracted + wired as low-tier default; eval matrix clean (18.5s); full suite 48 passed. |
| 2026-09-13 | Finale joint polish complete (train_bmd_finale_drive.ipynb, Drive contract): 5 ep @lr0=0.002 from loop-8 → 0.8477 full-val (+0.0184), per-class car 0.9189 auto 0.9171 moto 0.8887 bus 0.846 truck 0.8294 bicycle 0.6859; promoted to india-yolov8n-final (low-tier default); bench_detect 4.98 fps, bench_decide 1.11ms p50; eval still 11/11 wins; full suite 48 passed. |
| 2026-09-10 | Fast-green plan done (Steps 0/1/2/4; 3 deferred by measurement): decide path 1.68ms p95 @300 boxes (6× under 10ms budget) → estimator optimization dropped; engine scheduler gained demand-following greens (discharge + 15s efficiency floor, 7–50 bounds), starvation-bounded argmax order, mid-phase preempt; eval carries dec_p50/p95 + >10ms flag. Adaptive now beats fixed in all 11 scenarios (x3way 8.7→4.0 headline). scripts/bench_decide.py added. |
| 2026-09-18 | Steps 2+3 (Phase 5): monitoring — core/monitoring.py (4 histograms at bench boundaries, /metrics endpoint), zero new deps; pipeline — core/pipeline.py (DropOldestBuffer + StagedPipeline, dual-shape normalization) + bench_detect --stages (233.6ms detect, same variance band). bench_decide @300: 0.93/1.19ms (no histogram overhead); eval 11/11 wins, wall 18.7s; loop-fast 49 passed, new files flake8-clean. orjson/uvloop skipped by measurement. Only the TRT adapter remains (needs hardware). |
| 2026-09-18 | Phase 5 done via TensorRT rung: core/detection/adapters_tensorrt.py — TensorRTDetector subclasses OnnxDetector, swaps in ORT TRT-EP (fp16 + engine cache under models/trt_cache/<device>_<modelhash>/), fail-closed with onnx fallback in DetectorPort.create. 8 mock-based unit tests (provider gate, cache key, fp32 selection, both factory paths); high-tier fallback smoke-tested on CPU box. Native TRT+pycuda logged as upgrade path if ORT-TRT ever proves wall-bound. On-device latency validation pending Jetson hardware. |
| 2026-09-18 | Steps 0+1 (Phase 5 finish, hardware-unknown): hygiene gate — phase6.done added (table↔checkpoints parity), `.backboard/`+`.superbrain/` ignored, finale docs/scorecards/EDA notebooks committed, pilot+bmd metadata.json committed as provenance (weights stay local-only, `.onnx` ignored). Registry refs fixed — mid/high tiers + bench_detect/OnnxDetector/DetectorPort defaults now resolve to india-yolov8n-final; yolov8s artifact never existed. |
| 2026-09-18 | Phase C lab slice: `core/closed_loop.py` bridge (estimate→decide→actuate) + `scripts/run_closed_loop.py` CI-sim (`--ntcip-ip` = hardware handoff) + 12 integration tests; wire tests caught 2 real STMP bugs (OID continuation bits, >255B SET pack crash — real adapter had never sent a full plan). Full suite 82 passed. Still hardware-gated: real-controller STMP, on-device TRT latency, live capture thread. |
| 2026-09-21 | Policy ports (screenshot-in → green-out, plug-and-play): per-city `discharge_headways` + `cycle_budget_s` on CityProfile; weighted discharge greens; clockwise order default (argmax via flag); demand-share cap; `ManualRegistry` + `EmergencyEvent` with route-scoped manual-suppresses-EVP rule; `Independent` MARL slot on engine; `closed_loop.decide/run_frame` priority-aware with public `sim.decide` seam. Verify 92 passed/1 skipped; eval 11/11 wins, dec95 ≤0.11ms; bench_decide @300 2.16/2.93ms p50/p95 (<10ms). 4 order-cost regressions vs argmax accepted + attributed (BENCHMARKS.md). |
| 2026-10-14 | CI green again: CPU-only torch + no-cache installs fixed runner ENOSPC (Tests + Eval pass); black-format fix for new geometry tests; deck int8 card reflects KEEP. CD release step idempotent (checkout + notes off). |
| 2026-10-11 | int8 anchor (Colab full BMD-10k val, Drive-direct `val_int8_drive.ipynb`): fp32 0.8469 (reproduces 0.8477) vs v6b static-int8 0.8224 (delta -0.0245, 9.4fps CPU). Gate needed -0.02 -> KEEP fp32, `prefer_int8:false` unchanged. First alive static int8 (MinMax-QDQ + fp32 score/box tail); recipe persisted in `requant_int8_v2.py`. Report: `evals/results/anchor_bmdval_2026-10-11.txt`. |
| 2026-10-11 | Cross-dataset int8 (local TrafficCAM-180 val): fp32 0.4882 (reproduces 09-21 claim) vs v6b 0.4646 (delta -0.0236, same -0.024 signature as BMD). ITD/HeTra/IDD unevaluated (no local copies). |
| 2026-10-11 | Notebooks Drive-direct: finale_drive dual-path prep (JPG-contract copy / raw-PNG transcode) + v6 int8 recipe + fail-closed smoke assert; new `val_int8_drive.ipynb` (anchor only); Drive-FUSE pool copy threaded x32. Both compile. |
| 2026-10-11 | STMP GET parser implemented (`ntcip_stmp._parse_stmp_response` BER decode, fail-closed to defaults) + wire tests rewritten per docstring (9 passed loopback); mock adapter untouched. HW proof still needs a real controller. |
| 2026-10-11 | Estimator geometry configurable: `DetectorCalibration.frame_width_px/height_px` (default 640x480, behavior unchanged) + `test_estimator_geometry.py` (2 passed). Per-camera calibration is now data entry, not a code change. |
| 2026-09-21 | Real-data QA (TrafficCAM bring-up, local 2GB pull): converter handles labelme/bbox/RLE + 13-label census (LMV/MotorBike/Auto/e-Rickshaw/LCV/Tractor aliases); contract `--check` green on 2340 frames/78 videos. Found + fixed 3 detector-path defects: (1) static int8 emits all-zero scores → low tier back to fp32 (5.1–8.2 fps measured, above target); all pre-09-21 int8 quality claims void. (2) ONNX bbox emitted (x,y,w,h) vs (x1,y1,x2,y2) contract → queues silently empty on real frames → fixed + regression test. (3) `_nms` ignored `iou_threshold` → wired, default 0.45 kept (F1-neutral per greedy matching P.84/R.38). First real numbers: queue RMSE 28.9 proxy (labels-vs-queue-zone caveat; hybrid FIRE not actionable without hand-count GT). |
