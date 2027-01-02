# Adaptive Traffic Signal Timer

Camera-based adaptive signal timing for Indian junctions. A YOLOv8n detector (6 classes) estimates the queue per approach, and a policy pipeline sizes each green to that queue within safety bounds. Lab-validated prototype — not yet deployed on live municipal controllers.

[![CI](https://github.com/Bobbymkr/Traffic-Signal-Project/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Bobbymkr/Traffic-Signal-Project/actions)
[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

**[Interactive demo](https://bobbymkr.github.io/Traffic-Signal-Project/)** · [Film & evidence](docs/FILM.md) · [Benchmarks](docs/BENCHMARKS.md) · [Documentation](docs/README.md) · [GPU training](docs/GPU_CLI.md)

## Contents

- [Demo](#demo)
- [Status and results](#status-and-results)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Run it](#run-it)
- [Architecture](#architecture)
- [Training](#training)
- [Configuration](#configuration)
- [Testing and operations](#testing-and-operations)
- [Contributing](#contributing)
- [For AI agents](#for-ai-agents)
- [License and credits](#license-and-credits)

## Demo

[![Top-down walkthrough preview — open the interactive demo](docs/media/walkthrough-preview.gif)](https://bobbymkr.github.io/Traffic-Signal-Project/)

The [interactive industry demo](https://bobbymkr.github.io/Traffic-Signal-Project/) leads with an 88-second narrated film and a playable fixed-vs-adaptive junction simulation; the full evidence library sits below it. (GitHub strips scripts in `README.md`, so the demo lives on Pages.)

[Interactive demo](https://bobbymkr.github.io/Traffic-Signal-Project/) · [115s walkthrough](https://github.com/Bobbymkr/Traffic-Signal-Project/releases/tag/walkthrough-v1) · [45s trailer](https://github.com/Bobbymkr/Traffic-Signal-Project/releases/tag/trailer-v1) · [15:40 evidence film](https://github.com/Bobbymkr/Traffic-Signal-Project/releases/tag/film-v1) · [Chapter guide and limits](docs/FILM.md)

> [!IMPORTANT]
> Lab-validated prototype, not field-deployed: no live municipal controller hardware yet, and throughput falls in 2 of 11 simulated scenarios. The registry's static-int8 artifact is void (see below) — low tier runs FP32.

**Project:** Kunj R Moradiya (final-year B.Tech IT, CHARUSAT). Research paper *"Transponder-Free Emergency Vehicle Pre-emption and Adaptive Signal Control for Heterogeneous Indian Urban Traffic Using DQN and YOLOv8"* — first author, selected for Springer proceedings, presented at ICT4SD 2026 (Goa).

## Status and results

Canonical model: `models/registry/india-yolov8n-final/` (Git LFS, FP32 ONNX).

| Result | Value | Tag |
|---|---|---|
| Detector mAP50, BMD-45 full validation (10k) | **0.8477** (+0.0184 vs loop-8's 0.8293) | MEASURED |
| Per-class mAP50 | car 0.9189 · auto 0.9171 · moto 0.8887 · bus 0.8460 · truck 0.8294 · bicycle 0.6859 | MEASURED |
| Inference, CPU FP32 ONNX | **5.1–8.2 fps** on real frames · 3.0M params, 11.7 MB, opset 17 | MEASURED |
| Planner decision latency | p50 1.11 ms / p95 1.83 ms at 300 detections (budget 10 ms) | MEASURED (lab) |
| Eval matrix, adaptive vs fixed | **15/15** configured scenarios (11 baseline + 4 city profiles, `scorecard_1798623655.json`); wait **−5.4% to −80.5%** (**−19.26% to −75.25%** across 11 baseline scenarios; throughput lower in 2) | SIMULATED |
| Historical Surat review run | 15/15 wins (11 baseline + 4 Surat incidents, `scorecard_1790419766.json`) | SIMULATED |
| Test gates | loop-fast 297 passed · full verify 304 passed (0 skipped) | MEASURED |

Honest limits, measured:

- The same model scores **0.488 mAP50 on TrafficCAM** vs 0.8477 on BMD-45 — a real domain gap. It also has no travel-direction output.
- An open-vocabulary VLM (Cactus Mirage) was tested on the same 180 labelled TrafficCAM frames and rejected; see `playground/experiments/mirage/README.md`.
- Fixes, decisions and open gaps from the video test are recorded in [docs/VIDEO_TEST_DECISION_RECORD.md](docs/VIDEO_TEST_DECISION_RECORD.md). Do not read a demo number as proof of accuracy without hand counts.

<details>
<summary>INT8 and the TrafficCAM candidate — why FP32 stays canonical</summary>

The finale's static-int8 artifact emits all-zero scores (degenerate quantization, 2026-09-21 Detector QA), so every pre-2026-09-21 int8 quality claim is void; latency rows stand. A repaired int8 (v6b, 0.8224 full-val, 9.4 fps) missed the −0.02 gate by 0.0045 and is staged, not promoted — low tier runs FP32 (`prefer_int8: false` in `configs/device.yaml`) until a verified int8 passes. The TrafficCAM fine-tune (+30% on TrafficCAM val) is likewise a staged local-only registry; the finale model stays canonical. Details: [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

</details>

## How it works

```mermaid
flowchart LR
    A[Cameras at the junction] --> B[AI detects vehicles]
    B --> C[Queue estimated per lane]
    C --> D[Green time adapted]
    D --> E[Signals and connected vehicles]
    E -.->|measured in simulation| F[Less waiting, less congestion]
```

Different depths for different readers: [frame-to-green journey](docs/ARCHITECTURE.md#2-frame-to-green-journey) (runtime flow with numbers) · [layered system view](docs/ARCHITECTURE.md#3-layered-system-view) (implementers) · [code map](docs/ARCHITECTURE.md#4-code-map-for-contributors) (where to start).

## Quick start

Python 3.11+ required. Docker is only for the production stack; a GPU helps training but CPU suffices for sim and eval.

Windows (the primary development host):

```powershell
git clone https://github.com/Bobbymkr/Traffic-Signal-Project.git
cd Traffic-Signal-Project
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
.venv\Scripts\python.exe -m pytest tests/unit tests/integration -q -x --no-header -p no:cacheprovider
```

<details>
<summary>Linux/macOS setup</summary>

```bash
git clone https://github.com/Bobbymkr/Traffic-Signal-Project.git
cd Traffic-Signal-Project
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
make loop-fast
```

</details>

Canonical gates (`Makefile` targets; full list in [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)):

```bash
make verify      # full suite + lint + type-check (pre-push gate)
make eval        # adaptive-vs-fixed scenario matrix
make bench-sim   # simulation throughput (target >= 500 steps/s)
make bench-detect# detection fps/latency against the registry model
```

Production stack (Docker): `make docker-build && make docker-up` — API `:8000`, dashboard `:8501`, Grafana `:3000`, Prometheus `:9090`. Requires `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `GRAFANA_PASSWORD`, `SECRET_KEY` (>=32 chars), `API_KEY` (>=16 chars), `CORS_ORIGINS`, and SNMPv3 credentials (`NTCIP_SNMP_USER`, `NTCIP_SNMP_AUTH_KEY`, `NTCIP_SNMP_PRIV_KEY`) in `.env` or environment.

## Run it

### Dashboard

```bash
make run-demo
# Windows, venv interpreter (a bare `streamlit` picks the system install):
.venv\Scripts\python.exe -m streamlit run src/adaptive_traffic/ui/app.py --server.port 8503
```

Open `http://localhost:8503`: 7 pages — System Overview, Dashboard (simulated city), Live Demo, Video Test, Algorithm Comparison, Impact Metrics, Settings. Every number on screen is tagged **MEASURED** (read from disk), **ILLUSTRATION** (modelled) or **SPEC** (not built). Impact projections are priced in rupees/litres/tonnes with dated per-city rates (`src/adaptive_traffic/config/india_rates.py` and `src/adaptive_traffic/ui/_india.py`).

### API server

```bash
make run-dev
# or: uvicorn adaptive_traffic.api.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive docs at `http://localhost:8000/docs` (disabled in `production`); metrics at `GET /api/v1/metrics` when `PROMETHEUS_ENABLED=true`.

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/health` (`/ready`, `/live`), `/api/v1/version`, `/api/v1/metrics` | Health, readiness, version, Prometheus scrape |
| `GET /api/v1/signals/` · `POST /api/v1/signals/{id}/timing` | List controllers · push timing via STMP |
| `GET /api/v1/signals/{id}/health` | SNMP monitoring status |
| `GET /api/v1/signals/{id}/v2x/queue-refinement` · `POST …/v2x/spat` | BSM queue refinement · SPAT transmit |
| `POST /api/v1/detection/detect` (`/detect/batch`, `/cameras/*`) | Vehicle detection |
| `POST /api/v1/analytics/forecast` · `GET /api/v1/analytics/recommendations/{id}` | Forecast · timing recommendations |

### Simulations and closed loop

```bash
# closed loop (mock STMP by default; add --ntcip-ip <controller-ip> for hardware)
python scripts/run_closed_loop.py --help
python scripts/run_video_loop.py --video path/to/clip.mp4 --city mumbai --detection-time 5 --cycle-s 30

# all-in-one video test: per-frame counts + greens + report (also the UI "Video Test" page)
python scripts/run_video_test.py --video data/video_inputs/clip.mp4 --city mumbai --max-frames 50

# score registries on the 180 labelled TrafficCAM frames; 4-point homography calibration
python scripts/score_registries.py --max-frames 180 --out-json output/video_test/score_full.json
python scripts/calibrate_junction.py --camera-id cam_1 --direction north --points 420,680 860,680 740,260 540,260 --out configs/calibration_example.json
```

<details>
<summary>Simulation from Python</summary>

```python
from adaptive_traffic.config.city_profile import get_city_profile
from adaptive_traffic.core.simulation.engine import create_intersection, create_simulation

city = get_city_profile("mumbai")
sim = create_simulation({"time_step": 0.1, "max_time": 3600}, city_profile=city)
sim.add_intersection(create_intersection(
    {"id": "main", "approaches": ["north", "south", "east", "west"]},
    city_profile=city,
))
for _ in range(1000):
    sim.step()
    if _ % 100 == 0:
        print(sim.get_network_stats())
```

</details>

## Architecture

Dependency rule: `core/domain.py ← ports ← adapters`. Heavy CV libs (`torch`, `ultralytics`, `onnxruntime`) belong only inside detection adapters; API routes import ports, adapter factories, `config.*` and `core/analytics` cleanly; UI reads configs/eval scorecards and uses lazy closed-loop/subprocess seams without cross-importing the API or simulation internals. The policy pipeline (weighted-discharge greens, clockwise order, demand-share cap) lives in `src/adaptive_traffic/core/control/policies.py`; actuation goes through `closed_loop.py` to NTCIP STMP, with J2735 SPAT broadcast and BSM receive. City profiles (Mumbai, Delhi, Bangalore, tier-2 default) carry lanes, headways, bounds, weather and calibration, so per-city tuning is data, not code. Legacy controllers (`Fixed`/`Webster`/`Fuzzy`/`DQN`) are dormant alternatives, unwired from eval and closed-loop.

| Tier | Backend | Model | Notes |
|---|---|---|---|
| low | ONNX FP32 | india-yolov8n-final | ~5 fps target on any CPU box |
| mid | ONNX FP32 | india-yolov8n-final | GPU/NPU machines |
| high | TensorRT FP16 + engine cache, ONNX fallback | india-yolov8n-final | Jetson; on-device latency validation pending hardware |

New detection backend = an adapter exposing `create_detector` + a `backend:` entry in `configs/device.yaml`; class names, headways and colours come from `configs/classes.yaml`. Wiring points and NTCIP/J2735 details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

<details>
<summary>Project structure</summary>

```
configs/            device.yaml (tier -> backend/model), city_profiles/, evals/, docker/
src/adaptive_traffic/
  api/routes/       health, signals, detection, analytics
  ui/               Streamlit app (7 pages) + _facts/_india data
  config/           settings.py, city_profile.py, india_rates.py
  core/             domain.py · ports/ · detection/ adapters · control/policies.py
                    simulation/ · analytics/ (queue estimation, calibration, robustness_eval)
                    closed_loop.py · pipeline.py · video_runner.py · monitoring.py
  adapters/         NTCIP STMP/SNMP, J2735 + factories
evals/runner.py     scenario matrix (make eval)
scripts/            bench_*, run_closed_loop, run_video_*, calibrate_junction,
                    score_registries, gpu.py (agent Colab CLI)
tests/              unit / integration (+ performance, security)
notebooks/          train_bmd_finale_drive (canonical), train_bmd_loop, TrafficCAM loop
models/registry/    india-yolov8n-final (canonical, LFS)
docs/               see docs/README.md (index)
```

</details>

## Training

| Path | Purpose |
|---|---|
| `notebooks/train_bmd_finale_drive.ipynb` | Canonical finale: 5-epoch polish from loop-8 (lr 0.002), ONNX export, registry packaging |
| `scripts/gpu.py` | Headless Colab T4 training via the official `colab` CLI — detached jobs, ledgers, salvage-on-failure; see [docs/GPU_CLI.md](docs/GPU_CLI.md) |
| `notebooks/train_bmd_loop.ipynb` | 8-loop cumulative chain (`images_000` → `images_007`) |
| `notebooks/train_trafficcam_loop.ipynb` | TrafficCAM fine-tune (staged candidate, not promoted) |

Each loop: prep (COCO→YOLO) → train → validate on the official 10k set → export ONNX opset 17 → package to `models/registry/<name>/` → update `configs/device.yaml`. Data contract: [docs/DATASET_SPEC.md](docs/DATASET_SPEC.md). Promotion gates (`make verify`, `make eval`) are unchanged and manual.

## Configuration

Full variable list in `.env.example`; schema in `src/adaptive_traffic/config/settings.py`. The ones that matter first:

| Variable | Default | Purpose |
|---|---|---|
| `ENVIRONMENT` | `development` | development / staging / production |
| `API_HOST` / `API_PORT` | `0.0.0.0` / `8000` | API bind |
| `YOLO_MODEL_PATH` | `yolov8n.pt` | Fallback model (registry via `configs/device.yaml` wins) |
| `YOLO_CONFIDENCE_THRESHOLD` | `0.5` | Base confidence (low tier uses 0.45) |
| `CONTROLLER_TYPE` | `fixed` | Legacy dormant selector; canonical path is the policy pipeline |
| `MIN_GREEN_TIME` / `MAX_GREEN_TIME` | `10` / `60` | Signal bounds (city profiles override) |
| `CITY_PROFILE` | `tier2_default` | mumbai / delhi / bangalore / tier2_default |
| `NTCIP_CONTROLLER_IP` / `NTCIP_STMP_PORT` | `127.0.0.1` / `5000` | STMP actuation target |
| `J2735_BSM_PORT` / `J2735_SPAT_PORT` | `1735` / `1736` | V2X receive / transmit |

City profile JSONs live in `configs/city_profiles/` (select with `make set-city CITY=mumbai`).

## Testing and operations

```bash
make loop-fast   # unit + integration, <30s target
make verify      # full suite + lint + type-check (pre-push gate)
```

Marker subsets (`-m unit|integration|performance|security`) exist for focused runs; CI runs the full suite, lint and the eval matrix. Conventions and the hand-count ground-truth protocol: [docs/TESTING_DOCUMENTATION.md](docs/TESTING_DOCUMENTATION.md).

- **Monitoring:** Prometheus at `GET /api/v1/metrics` (404 unless `PROMETHEUS_ENABLED=true`; requires `X-API-Key` in `production`); phase histograms `traffic_detect/estimate/decide/actuate_seconds`. Watch average wait, throughput, queue error, cycle length, detection fps, decide p50/p95 (budget: under 10 ms).
- **Security:** API-key + JWT auth, configurable CORS, per-endpoint rate limits, Pydantic validation on all inputs. Production fails closed on unsafe configuration (default secrets, wildcard CORS, missing SNMPv3 credentials).

> [!WARNING]
> Change `SECRET_KEY` and `API_KEY` before any deployment. Bandit runs in CI (`make lint` / `security-scan`); dependency audit runs offline or manually.

## Contributing

1. Branch from `main`: `git checkout -b feat/<slug>`
2. `make loop-fast` early, `make verify` before pushing; open a PR against `main` (branch protection requires the CI checks)
3. Standards: Black (line length 100), isort (Black profile), flake8, mypy, Google-style docstrings
4. After any `make bench-*` run, update `docs/BENCHMARKS.md`; after any phase, update `docs/MASTER_PLAN.md` §7
5. Heavy ML/CV imports (`torch`, `ultralytics`, `onnxruntime`) belong only inside detection adapters; UI and API layers never cross-import each other.

## For AI agents

Read `AGENTS.md` first (verification gates are the only entry points — `make loop-fast` / `make verify`; dependency rule; training via `scripts/gpu.py`, never the Colab UI), then `MEMORY.md` (project facts) and `llms.txt` (documentation map). Two traps that waste hours: always run Streamlit via `.venv\Scripts\python.exe -m streamlit …` (a bare `streamlit` resolves the system install and fails), and use `graphify query "<question>"` before grepping a codebase question.

## License and credits

Apache License 2.0 — see [LICENSE](LICENSE).

- Upstream simulation baseline: [mihir-m-gandhi/Adaptive-Traffic-Signal-Timer](https://github.com/mihir-m-gandhi/Adaptive-Traffic-Signal-Timer) (Copyright 2020 Mihir Gandhi, Apache-2.0)
- Ultralytics YOLOv8, ONNX Runtime, FastAPI, Streamlit, PyTorch, OpenCV
- IISc BMD-45 and TrafficCAM dataset providers

Issues: [GitHub Issues](https://github.com/Bobbymkr/Traffic-Signal-Project/issues)
