# Video Test and Detection — decision record

*Last updated 2026-12-09. This is the one place to answer: what was wrong,
what we decided, what we proved, what improved, and what is still open.*

## 1. Who this is for

An operator running a clip, a presenter showing results, or a reviewer asking
whether the claims are honest. Read this before quoting a number from a demo.

## 2. Claim limits — read first

- The system counts vehicles by **type** and by **picture position**. It does
  not know which way a vehicle is travelling.
- Green time is computed for the vehicles the model **found**, not for every
  vehicle in the frame. A missed vehicle never reaches the timing maths.
- Controller writes go to a **mock** by default. A real write needs an operator
  lease, camera calibration, and a real controller IP.
- The verdict is **not checked** without hand counts. Never say "validated",
  "accurate", or "optimal" on a run that has no ground truth.
- Every number in the UI and in reports is tagged MEASURED (read from a run),
  ILLUSTRATION (a model), or SPEC (not built). No dollars, no gallons.

## 3. What needed fixing

| # | Finding | Evidence |
|---|---|---|
| 1 | The model knows only six classes | `models/registry/india-yolov8n-final/metadata.json`. BMD-45's 13 finer classes were merged by `MERGE_B` in `scripts/prepare_dataset.py:36`; "Other" and pedestrian were dropped. The model cannot output a name it was never taught. |
| 2 | No travel direction | The detector runs one frame at a time and returns box + class + confidence. No tracking exists in `src/`. Direction is guessed from picture position in `core/analytics/queue_estimator.py:208-223`. Opposite approaches share one green at `core/simulation/engine.py:88`. |
| 3 | Most vehicles were missed on flyover footage | 47 labelled vehicles in `frame0.jpg`; 10 found before the fixes. |
| 4 | Domain mismatch | Recorded mAP50 is 0.8477 on BMD-45 validation but 0.488 on TrafficCAM (`BENCHMARKS.md`, Head-to-Head section). Same code, different weights and footage. |
| 5 | The image was stretched, not letterboxed | `adapters_onnx.py` used `cv2.resize(frame, (640,640))`, squashing 1920x1080 into a square the model was not trained on. |
| 6 | Overlapping boxes were deleted | 98 candidate boxes above confidence 0.45 collapsed to 10 boxes at NMS IoU 0.45. Bunched two-wheelers were treated as duplicates. |
| 7 | Per-class thresholds could not take effect | `_decode` filtered at the global 0.45 before applying class thresholds, so bicycle 0.35 and auto 0.4 were unreachable. Fixed; no measurable change on these frames. |
| 8 | No single screen for the chain | Results lived in the `run_frame` dict, CLI text, and shadow JSONL only. |
| 9 | `decide` time was missing | `stage_ms` carried detect and estimate but no decide timing. |

## 4. Decisions taken

| Decision | Why | What was rejected |
|---|---|---|
| Keep the timing algorithm unchanged | Evidence pointed upstream, at detection. Timing maths was not the cause. | A new algorithm; DQN / MARL / forecaster wiring |
| CLI writes artifacts, the UI polls them | Repo dependency rule: UI must not import engine internals. Same subprocess seam as the Live Demo page. | Importing `run_frame` into Streamlit |
| Record `decide` ms in `run_frame` | The screen claims to monitor every step; one step was invisible. | Leave the rail showing a blank number |
| Letterbox fix in the shared ONNX adapter | Wrong geometry affects every caller; correctness comes before tuning. | Leave the stretch and only move knobs |
| IoU default 0.6 in the video test only | Measured recall gain without changing canonical registries or `device.yaml`. | Change the global detector default |
| TrafficCAM weights opt-in via `--registry` | Slight measured gain on flyover footage; the weights are marked candidate, not canonical. | Promote them as the default |
| Mock STMP by default | Lab safety: no demo should write a real signal. | Real controller write in a presentation |
| Verdict only with hand counts | Authority counts have not arrived; no fabricated accuracy. | Claim "validated" |
| Present / Operator switch, one run | Two audiences, one truth; density changes, data does not. | Two separate dashboards |
| Direction left unsolved in v1 | It needs tracking across frames or calibrated lane geometry, not a model tweak. | Invent direction from picture position |
| Build a repeatable 180-frame score before tuning further | Six frames were not enough to choose weights or knobs. | Pick settings from one clip |
| Keep tiling opt-in | It adds recall but costs precision and about 5x inference time. | Make 2x2 tiles the default |
| Reject two-model merge | On 30 frames it gave 0.211 recall / 0.932 precision vs 0.207 / 0.974 for TrafficCAM alone. | Keep an ensemble that buys nothing |
| Test Mirage as an open-vocabulary detector | It can name vehicles outside six classes; worth measuring before accepting the class ceiling as permanent. | Assume open vocabulary alone solves the problem |
| Reject Mirage for promotion | On 180 frames it scored 0.180 recall / 0.481 precision at IoU 0.5, with 2202 non-vehicle objects and ~5 s/frame latency. Gate required +0.05 recall at precision ≥ 0.90. Full evidence: `playground/experiments/mirage/README.md`. | Change the canonical detector on a vendor demo claim |
| Replace the closed detection factory with a generic loader | `DetectorPort.create` imports `adapters_<backend>.create_detector` with a strict name allowlist. A new backend needs an adapter file plus a `device.yaml` entry, no core edit. | Editing core per model; entry points (new dependency) |
| Move class identity into `configs/classes.yaml` | Model names, headway keys, aliases and colours load from one file. Two namespaces stay separate; a CI test asserts agreement with registry metadata. | Codegen from metadata; collapsing names into one namespace |
| Make unknown classes fail closed | `normalize_class` returns an `unknown` bucket, never `car`; unknown objects get no headway and the warning is logged once per name. | Inventing a 2 s discharge rate for a vehicle the policy does not know |
| Discover UI models from registry metadata | `_facts.py` lists registries and `video_test.py` builds options from them; ensemble pairing is path-driven. | Hard-coded "Device default" / "TrafficCAM fine-tune" labels |
| Fail closed on unsafe production profiles | `validate_production_profile` rejects default/short secrets, wildcard CORS, direct timing, dormant controllers and missing SNMPv3 credentials; API lifespan and the leased runner enforce it. | Warn-only config checks that still start actuation |
| Authenticate every non-health API route in production | Shared constant-time API-key dependency covers signals, detection uploads, analytics and metrics; timing plans are no longer anonymous writes. | Protecting only the timing POST while leaving adjacent writes open |
| Bound STMP replies and validate the sender | Responses must come from the configured controller address; at most three invalid replies are tolerated per attempt so a spoof flood cannot spin the receiver. | Trusting any UDP packet with a guessed transaction ID |
| Pin cosign trust in deployment config, not in the lease | Production leases require an allowlisted identity and the pinned OIDC issuer from settings; expiry comparisons are timezone-safe. | A lease file choosing its own trust root |
| Gate supply chain in CI | Dependabot and CodeQL enabled; Bandit medium+ is a CI step; Docker build context excludes local data/artifacts; Compose requires operator-supplied passwords and binds data services to localhost. | Manual-only scans and shipped default credentials |
| Base playground freshness on content fingerprints, not git history | GitHub's shallow PR checkout made `git log` return the synthetic merge commit, failing CI spuriously. The validator now hashes canonical file contents (line-ending normalised); git SHA is provenance only, and a merely stale experiment warns instead of failing. | `fetch-depth: 0` workaround that keeps a fragile history dependency |
| Move advanced detection settings into the Operator layer | NN/g progressive disclosure: show frequent essentials first, advanced only on request. Present stays clean. | Showing tile and ensemble controls to a presenter |
| Use native Streamlit patterns (segmented control, horizontal wrapping bar, bordered metric cards with deltas, row dialog) | Streamlit 1.62 best practices and advanced-dashboard guidance; native elements inherit theme, accessibility and upgrades. | Custom HTML cards and a horizontal radio |
| Show the approved plan under the proposed plan and explain the green arithmetic | WhatIfDesign: every KPI needs context; a number without a reference point is hard to trust. | A faded strip with no stated reason |

## 5. Steps that proved the work

| Step | Command or action | Result |
|---|---|---|
| Unit and integration gate | `pytest tests/unit tests/integration -q -x --no-header -p no:cacheprovider` | 227 passed (at record date; current loop-fast: 270 — see `AGENTS.md`) |
| Full gate | `pytest -q` | 234 passed, 1 unrelated deprecation warning (at record date; current verify: 277) |
| Security scan | `bandit -r src/adaptive_traffic/api src/adaptive_traffic/adapters src/adaptive_traffic/core -ll --skip B104,B106` | clean (exit 0); also a CI step |
| Lint on touched files | `flake8 --max-line-length=100 --extend-ignore=E203,W503` | 0 findings |
| Page load | headless `AppTest`, switch to Video Test | no exceptions; Model, Box overlap, Tile grid and second-model controls present |
| Repeatable score | `score_registries.py` on 180 labelled frames, four configs | recall 0.174–0.267, table in `BENCHMARKS.md` |
| Tiling score | same, 2x2 tiles, two registries | recall up to 0.320, precision down to 0.874; kept opt-in |
| Label check in report | six-frame clip built from val frames, `--gt-labels-dir` | report shows recall 0.202 with 57 of 282 matched |
| Real browser check | Streamlit on port 8503, Chrome at 1422 px and 1000 px, Present and Operator | no page exceptions; run bar stays on one row; Present hides advanced settings; results show phase names, approved plan and frame cards |
| Mirage probe | `mirage_probe.py`, 180 frames, both modes | 4248 objects; unknown names flagged; describe p50 4970 ms; extract p50 3768 ms |
| Mirage score | `score_registries.py --candidate-jsonl`, IoU 0.5 and 0.6 | recall 0.180 / 0.145, precision 0.481 / 0.387; gate not met |
| CLI smoke, before fixes | `run_video_test.py --video data/video_inputs/sample_trafficcam.mp4 --max-frames 6` | 51 detections; all four artifacts produced |
| CLI smoke, canonical weights, IoU 0.6 | same command, new default | 67 detections |
| CLI smoke, TrafficCAM weights, IoU 0.6 | add `--registry models/registry/india-yolov8n-trafficcam` | 70 detections; report records model and IoU |
| Recall check | 6 BLR frames, 281 labelled vehicles, greedy one-to-one match at box IoU 0.5 | table below |
| Graph | `graphify update .` | rebuilt, 2317 nodes |

The sample clip is a six-frame repeat built from existing BLR trafficcam frames.
It proves the pipeline runs end to end; it does not prove timing is correct.

## 6. Final measured improvement

| Config | Predicted boxes | Correctly matched | Recall | Precision |
|---|---:|---:|---:|---:|
| Old: stretch resize, IoU 0.45 | 51 | 50 | 0.178 | 0.980 |
| Letterbox alone, IoU 0.45 | 48 | 46 | 0.164 | 0.958 |
| Letterbox + IoU 0.6 | 69 | 67 | 0.238 | 0.971 |
| TrafficCAM candidate + IoU 0.6 | 71 | 70 | 0.249 | 0.986 |

In plain words: correctly matched vehicles went **50 → 67 → 70**. Recall went
**17.8% → 23.8% → 24.9%**. The gain comes from NMS IoU 0.6, which stops
deleting overlapping bikes. Letterbox alone did **not** improve recall on these
frames; it is kept because stretching a wide road into a square was wrong.

Even the best setting finds only a quarter of labelled vehicles. That is a
measurement of one flyover clip, not a promise about your camera.

The same comparison was then repeated on all 180 labelled validation frames.
That is the authoritative table now; the six-frame numbers above remain as the
history of the first probe.

| Config | Matched | Recall | Precision |
|---|---:|---:|---:|
| finale, IoU 0.45 | 952 | 0.174 | 0.873 |
| finale, IoU 0.6 | 1283 | 0.234 | 0.834 |
| TrafficCAM, IoU 0.45 | 1123 | 0.205 | 0.969 |
| TrafficCAM, IoU 0.6 | 1463 | 0.267 | 0.954 |
| finale, IoU 0.6, 2x2 tiles | 1576 | 0.288 | 0.777 |
| TrafficCAM, IoU 0.6, 2x2 tiles | 1753 | 0.320 | 0.874 |

Best balanced setting: TrafficCAM weights at IoU 0.6 — 0.267 recall at 0.954
precision. Tiles reach 0.320 recall but lose precision and take about five
times longer, so they stay opt-in. Two-model merge gave no gain and was
removed from the recommended path.

## 7. Still open — do not hide these

1. Recall is 27% on 180 labelled frames (32% with tiles). The real authority feed has not been tested.
2. No direction-of-travel classification. It needs tracking across frames or calibrated geometry.
3. Calibration JSON and hand-count CSV have not arrived. Until then, direction comes from picture position and the verdict stays "not checked".
4. No real NTCIP controller write has been tested; all demo writes are mock.
5. The browser check used 1422 px and 1000 px; narrower phone layouts have not been reviewed.
6. Per-class confidence thresholds are fixed but produced no measurable gain on these frames.
7. `docs/CLAUDE.md` previously described an unrelated Jetro platform; it was replaced with project truth on 2026-12-09.
8. The recall check is class-agnostic: a correct box of the wrong class still counts as a hit.
9. Mirage was tested and rejected; the six-class ceiling remains. A future test needs vehicle-only regions or fine-tuning on the missing classes.

## 8. How to reproduce

```bash
# Start the screen
.venv\Scripts\python.exe -m streamlit run src/adaptive_traffic/ui/app.py --server.port 8503

# Or run the command directly
.venv\Scripts\python.exe scripts/run_video_test.py \
  --video data/video_inputs/clip.mp4 --city mumbai --max-frames 50

# Try the local TrafficCAM candidate on flyover footage
.venv\Scripts\python.exe scripts/run_video_test.py \
  --video data/video_inputs/clip.mp4 --city mumbai --max-frames 50 \
  --registry models/registry/india-yolov8n-trafficcam

# Look at the road in 2x2 zoomed tiles (more recall, less precision, slower)
.venv\Scripts\python.exe scripts/run_video_test.py \
  --video data/video_inputs/clip.mp4 --city mumbai --tiles 2

# Compare registries, IoU values and tiling on all 180 labelled frames
.venv\Scripts\python.exe scripts/score_registries.py --max-frames 180 \
  --out-json output/video_test/score_full.json

# Add the authority hand counts when they arrive
.venv\Scripts\python.exe scripts/run_video_test.py \
  --video data/video_inputs/clip.mp4 --city mumbai \
  --gt-csv data/video_inputs/hand_counts.csv \
  --calibration configs/calibration_example.json

# Check detection recall against YOLO boxes (Nth label = Nth frame)
.venv\Scripts\python.exe scripts/run_video_test.py \
  --video data/video_inputs/clip.mp4 --city mumbai \
  --gt-labels-dir data/trafficcam/labels/val
```

Results land in `output/video_test/ui_run/` when run from the screen, or in the
`--out-dir` you pass to the command. `report.md` records the model and IoU used.

## 9. Where the facts live

| Fact | File |
|---|---|
| Class list, mAP, provenance | `models/registry/india-yolov8n-final/metadata.json` |
| Class merge and dataset contract | `docs/DATASET_SPEC.md` |
| Measured numbers and head-to-head | `docs/BENCHMARKS.md` |
| Phase status | `docs/MASTER_PLAN.md` section 7 |
| Day-to-day operation | `docs/EASY_START_GUIDE.md` |
| Agent instructions and gates | `AGENTS.md`, `MEMORY.md` |
| This decision record | `docs/VIDEO_TEST_DECISION_RECORD.md` |
| Mirage A/B evidence | `playground/experiments/mirage/README.md` |

## 10. Change log

| Date | Change |
|---|---|
| 2026-12-09 | Video Test screen, streamed artifacts, Present/Operator views, shadow verdict only with hand counts. |
| 2026-12-09 | Letterbox preprocessing, IoU 0.6 in the video test, opt-in TrafficCAM registry, `decide` timing; recall measured and recorded here. |
| 2026-12-09 | 180-frame scoring harness, per-class threshold fix, opt-in 2x2 tiling, rejected two-model merge, and detection recall in the report/UI. |
| 2026-12-10 | Screen redesign from current research: Present/Operator segmented control, operator-only advanced layer, wrapping run bar, KPI cards with deltas and sparklines, class legend and picture-zone overlay, approved-plan band, green-time derivation, progress/skeleton, frame-details dialog and last-five-run history. |
| 2026-12-11 | Mirage A/B probe on all 180 labelled frames; gate not met; rejected for promotion. Evidence and mapping rules in `playground/experiments/mirage/README.md`. |
| 2026-12-11 | Modularity fixes: fixed `model_path` typo, generic backend loader, `configs/classes.yaml` single source, unknown-class `unknown` bucket, UI model discovery. Mirage result now stamped STALE because the class policy changed. |
| 2026-12-11 | Playground fingerprint fix: freshness is a content hash of canonical files, so shallow PR merge checkouts validate correctly. |
| 2026-12-11 | Security hardening: production-profile validation, authenticated API routes, bounded timing/image inputs, STMP sender validation, pinned cosign trust, timezone-safe leases, Bandit CI gate, Dependabot/CodeQL, required Compose secrets, broken `run_production.py` removed. |
