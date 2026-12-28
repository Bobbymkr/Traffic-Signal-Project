# Adaptive Traffic Signal Timer

> AI-powered adaptive traffic signal control system with real-time vehicle detection, dynamic signal timing optimization, and predictive analytics. Tuned for Indian traffic conditions (heterogeneous vehicle mix, monsoon weather, 3/4/5-way geometries).

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.165+-green.svg)](https://fastapi.tiangolo.com)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.28+-red.svg)](https://streamlit.io)
[![YOLOv8](https://img.shields.io/badge/YOLOv8-Ultralytics-orange.svg)](https://ultralytics.com)
[![Docker](https://img.shields.io/badge/Docker-Ready-blue.svg)](https://docker.com)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![CI](https://github.com/Bobbymkr/Traffic-Signal-Project/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Bobbymkr/Traffic-Signal-Project/actions)

## At a Glance

- **Author:** Kunj R Moradiya (Final-year B.Tech IT, CHARUSAT)
- **Research Paper:** *"Transponder-Free Emergency Vehicle Pre-emption and Adaptive Signal Control for Heterogeneous Indian Urban Traffic Using DQN and YOLOv8"* — first author; selected for Springer proceedings, presented online at **ICT4SD 2026** (Goa, 9–11 July 2026).
- **What it solves:** Replaces rigid fixed-time traffic timers with camera-based 6-class Indian vehicle detection (`car, auto, motorcycle, bus, truck, bicycle`), calibrated per-approach queue estimation, and starvation-bounded signal timing.
- **Measured today:** **0.8477 mAP50** on IISc BMD-45 10k val (`5.1–8.2 fps` CPU FP32 ONNX) and **11/11** custom synthetic simulation wins (**19.26–75.25%** lower average wait; throughput lower in 2 scenarios — scorecard_1789972903).
- **Honest scope:** Lab-validated prototype with unit, integration, and loopback controller tests (`0` skipped); **not yet field-deployed** on live municipal hardware.

## Watch the demos

[![Movable top-down vehicle walkthrough preview — click for the interactive industry demo](docs/media/walkthrough-preview.gif)](https://bobbymkr.github.io/Traffic-Signal-Project/)

Click it for the **interactive industry demo**: an 88-second narrated film (problem → detection → queue → plan → proof → limits), a playable fixed-vs-adaptive junction simulation, and the evidence library. (GitHub strips scripts inside `README.md`, so the demo lives on Pages.)

[Interactive industry demo — simulation + 88s film](https://bobbymkr.github.io/Traffic-Signal-Project/) · [115s walkthrough](https://github.com/Bobbymkr/Traffic-Signal-Project/releases/tag/walkthrough-v1) · [45s trailer](https://github.com/Bobbymkr/Traffic-Signal-Project/releases/tag/trailer-v1) · [15:40 evidence film](https://github.com/Bobbymkr/Traffic-Signal-Project/releases/tag/film-v1) · [Chapter guide &amp; limits](docs/FILM.md)

## How it works (30 seconds)

```mermaid
flowchart LR
    A[Cameras at the junction] --> B[AI detects vehicles]
    B --> C[Queue estimated per lane]
    C --> D[Green time adapted]
    D --> E[Signals and connected vehicles]
    E -.->|result| F[Less waiting, less congestion]
```

More views for other readers: [frame-to-green journey](docs/ARCHITECTURE.md#2-frame-to-green-journey) (how it works, with numbers) · [layered system view](docs/ARCHITECTURE.md#3-layered-system-view) (for implementers) · [code map](docs/ARCHITECTURE.md#4-code-map-for-contributors) (where to start contributing).

---

## BMD-45 Finale Results

Canonical model: `models/registry/india-yolov8n-final/` (Git LFS: fp32 ONNX canonical + registry metadata; the int8 artifact in the registry is void/not promoted — see note below).

| Metric | Value | Notes |
|--------|-------|-------|
| **mAP50 (full 10k val)** | **0.8477** | +0.0184 vs loop-8 (0.8293) |
| **Per-class mAP50** | car 0.9189, auto 0.9171, moto 0.8887, bus 0.8460, truck 0.8294, bicycle 0.6859 | Official BMD-45 10k val |
| **Inference speed** | **5.1-8.2 fps CPU (fp32)** | Low-tier runs fp32; see note below |
| **Model size** | 3.0M params (11.7 MB fp32 / 3.4 MB int8) | YOLOv8n, ONNX opset17 |
| **Training** | 8-loop chain (0.7949 to 0.8293) + 5-epoch joint polish at lr 0.002 from loop-8 | Colab T4; see `notebooks/` |
| **Eval matrix** | 11/11 adaptive wins over fixed-time (15/15 incl. Surat rally/cattle/VIP incident scenarios) | `make eval`; decide p95 under 3 ms at 300 detections |

Note (2026-09-21 Detector QA): the finale static-int8 artifact emits all-zero scores (degenerate quantization), so every pre-2026-09-21 int8 quality claim is void. Latency rows stand. Low tier runs fp32 (`prefer_int8: false` in `configs/device.yaml`) until a verified int8 is promoted. Update 2026-10-11: first alive static int8 (v6b, 0.8224 full-val, 9.4fps) missed the -0.02 gate by 0.0045 — staged, not promoted. The TrafficCAM fine-tune candidate (+30% on TrafficCAM val) is staged as a local-only alternative registry, not promoted: finale stays canonical. Details in `docs/BENCHMARKS.md`.

---

## Overview

Camera frames flow through detection into queue estimation, then a policy pipeline decides green durations, phase order, and caps, and actuates via NTCIP STMP (with J2735 SPAT broadcast to connected vehicles). City profiles (Mumbai, Delhi, Bangalore, tier-2 default) carry lanes, behavior, weather, and calibration data so per-city tuning never touches code.

### Key Features

| Feature | Description |
|---------|-------------|
| **Real-time Vehicle Detection** | YOLOv8 via ONNX Runtime (fp32/int8), Ultralytics (dev/GPU), TensorRT fp16 on Jetson with ONNX fallback |
| **Adaptive Signal Control** | Policy pipeline: weighted-discharge greens, clockwise order (argmax available), demand-share cap; manual priority and emergency-pre-emption logic (no emergency-vehicle detector class yet — that needs a separate model) |
| **Closed-Loop Actuation** | `src/adaptive_traffic/core/closed_loop.py`: estimate to decide to NTCIP STMP SET; mock-STMP CI sim plus `--ntcip-ip` hardware handoff |
| **Queue Estimation** | Pixel-to-meter geometry, per-class vehicle lengths, BSM fusion; per-class breakdown feeds the green policy |
| **City Profiles** | JSON profiles + `CITY_PROFILE` env var drive lanes, headways, signal bounds, weather, incident weights |
| **NTCIP 1202 / J2735 V2X** | STMP actuation (UDP 5000), SNMP monitoring (UDP 161), BSM receive (1735) + SPAT transmit (1736) |
| **Simulation and Eval** | Microscopic N-way sim (compatibility-graph scheduler, India behavior presets, monsoon weather states); 11-scenario adaptive-vs-fixed matrix |
| **Monitoring** | Prometheus phase histograms (detect/estimate/decide/actuate) at `GET /api/v1/health/metrics` |
| **Live Dashboard and REST API** | Streamlit dashboard + FastAPI; staged pipeline (drop-oldest buffer) ready for the edge runner |
| **Video Test screen** | Pick a clip in the project folder and watch frame, counts, green seconds and mock controller write on one screen. Present and Operator views share one run. See `docs/VIDEO_TEST_DECISION_RECORD.md` for fixes, decisions and honest limits. |

Legacy controllers (`Fixed`/`Webster`/`Fuzzy`/`DQN` in `src/adaptive_traffic/core/control/controllers.py`) are dormant alternatives, unwired from eval and closed-loop. Webster remains the documented fallback pattern.

**Detection plug-in:** a new backend needs an adapter exposing `create_detector` plus a `backend:` value in `configs/device.yaml`; `DetectorPort.create` loads it without a core edit. Class names, headways and colours come from `configs/classes.yaml`. **Detection limits:** the canonical model has six classes and no travel-direction output; on one labelled flyover frame it found 10 of 47 vehicles before fixes, and it scores 0.488 mAP50 on TrafficCAM vs 0.8477 on BMD-45. An open-vocabulary VLM (Cactus Mirage) was tested and rejected on the same 180 frames — see `playground/experiments/mirage/README.md`. Fixes already applied, decisions taken, measured results and open gaps are recorded in `docs/VIDEO_TEST_DECISION_RECORD.md`. Do not read a demo number as proof of accuracy without hand counts. Production runs fail closed on unsafe configuration (default secrets, wildcard CORS, missing SNMPv3 credentials or unpinned lease trust); see the security-hardening rows in `docs/VIDEO_TEST_DECISION_RECORD.md`.

---

## Architecture

Dependency rule: `core/domain.py <- ports <- adapters`. UI/API import services and `config.settings` only.

- [Layered system view](docs/ARCHITECTURE.md#3-layered-system-view) — ports, adapters, engine, config fan-out (for implementers).
- [Frame-to-green journey](docs/ARCHITECTURE.md#2-frame-to-green-journey) — runtime data flow with measured numbers.
- [Code map](docs/ARCHITECTURE.md#4-code-map-for-contributors) — which file to open first.
- Wiring points, NTCIP/J2735 details, city-profile table: `docs/ARCHITECTURE.md`.

### Hardware Tiers (`configs/device.yaml`)

| Tier | Backend | Model | Notes |
|------|---------|-------|-------|
| low | onnx (fp32; int8 until verified) | india-yolov8n-final | ~5 fps target on any CPU box |
| mid | onnx fp32 | india-yolov8n-final | GPU/NPU machines |
| high | tensorrt fp16 + engine cache, onnx fallback | india-yolov8n-final | Jetson; on-device latency validation pending hardware |

---

## Project Structure

```
.
├── README.md
├── configs/
│   ├── device.yaml               # hardware tier -> backend/model mapping
│   ├── development.yaml / staging.yaml / production.yaml
│   ├── city_profiles/            # mumbai, delhi, bangalore, tier2_default
│   ├── evals/scenarios.yaml      # eval matrix scenarios
│   └── docker/                   # compose, nginx, monitoring
├── src/adaptive_traffic/
│   ├── api/routes/               # health, signals, detection, analytics
│   ├── ui/                       # Streamlit app + pages
│   ├── config/                   # settings.py, city_profile.py
│   ├── core/
│   │   ├── domain.py             # shared dataclasses (no external deps)
│   │   ├── ports/                # DetectorPort, NTCIP/J2735 ports
│   │   ├── detection/            # ultralytics / onnx / tensorrt adapters
│   │   ├── control/policies.py   # canonical timing policies (Headway/Green/Order/Cap)
│   │   ├── control/controllers.py# dormant alternative controllers
│   │   ├── simulation/           # engine, behavior, weather
│   │   ├── analytics/            # queue_estimator, robustness_eval, forecaster
│   │   ├── closed_loop.py        # estimate -> decide -> actuate bridge
│   │   ├── pipeline.py           # staged pipeline (drop-oldest buffer)
│   │   ├── video_runner.py       # .mp4 / rtsp:// stream runner + phase-end sampling
│   │   ├── analytics/calibration.py # per-approach ROI polygons + 4-pt homography
│   │   └── monitoring.py         # Prometheus phase histograms
│   ├── adapters/                 # NTCIP STMP/SNMP, J2735 adapters + factories
│   └── services/                 # service layer (settings only)
├── evals/runner.py               # scenario matrix runner (make eval)
├── scripts/                      # bench_sim, bench_detect, bench_decide,
│                                 # run_closed_loop, run_video_loop, calibrate_junction,
│                                 # score_queue, profile_device, run_video_test,
│                                 # score_registries, gpu.py (agent Colab CLI)
├── tests/                        # unit / integration (+ performance, security)
├── notebooks/                    # train_bmd_finale_drive (canonical),
│                                 # train_bmd_loop (8-loop chain),
│                                 # train_trafficcam_loop, EDA/probe notebooks
├── models/registry/              # india-yolov8n-final (canonical, LFS);
│                                 # india-yolov8n-trafficcam (local-only alt)
├── docs/                         # ARCHITECTURE, BENCHMARKS, MASTER_PLAN (status board),
│                                 # DATASET_SPEC, SETUP_GUIDE, TESTING_DOCUMENTATION,
│                                 # GPU_CLI, VIDEO_TEST_DECISION_RECORD
├── .github/workflows/            # ci.yml, cd.yml
├── pyproject.toml
└── Makefile                      # loop-fast / verify / eval / bench-* targets
```

---

## Quick Start

### Prerequisites

- Python 3.11+
- Docker and Docker Compose (production only)
- CUDA-enabled GPU (recommended for training/dev detection; CPU suffices for sim + eval)

### Local Setup (Windows)

```powershell
git clone https://github.com/Bobbymkr/Traffic-Signal-Project.git
cd Traffic-Signal-Project

python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -e ".[dev]"
Copy-Item .env.example .env

.venv\Scripts\python.exe -m pytest tests/unit tests/integration -q -x --no-header -p no:cacheprovider
```

### Local Setup (Linux/macOS)

```bash
git clone https://github.com/Bobbymkr/Traffic-Signal-Project.git
cd Traffic-Signal-Project

python3 -m venv .venv
source .venv/bin/activate

pip install -e ".[dev]"
cp .env.example .env

make loop-fast
```

### Verify, Evaluate, Benchmark

```bash
make verify      # full test suite + lint + type-check (canonical gate)
make eval        # 11-scenario adaptive-vs-fixed matrix
make bench-sim   # simulation throughput (target >= 500 steps/s)
make bench-detect# detection fps/latency against the registry model
```

`Makefile` targets are the canonical verification interface. `docs/BENCHMARKS.md` is updated on every `make bench-*` run; `docs/MASTER_PLAN.md` section 7 (status board) on every phase completion.

### Production Deployment

```bash
make docker-build
make docker-up

# Services:
# - API: http://localhost:8000
# - Dashboard: http://localhost:8501
# - Grafana: http://localhost:3000
# - Prometheus: http://localhost:9090
```

---

## Usage

### Dashboard

```bash
make run-demo
# or (Windows, venv interpreter - a bare `streamlit` picks the system install):
.venv\Scripts\python.exe -m streamlit run src/adaptive_traffic/ui/app.py --server.port 8503
```

Open `http://localhost:8503`. Six pages: System Overview, Dashboard (simulated city),
Live Demo, Algorithm Comparison, Impact Metrics, Settings.

Every number on screen is labelled **MEASURED** (read from the registry metadata or the eval
scorecards on disk), **ILLUSTRATION** (modelled) or **SPEC** (not built in this release).
The Live Demo page runs the real pipeline on real Indian CCTV frames from the selected
city where footage exists (Delhi and tier-2 use a labelled proxy; no Surat footage), and
the Impact Metrics page prices its projections in rupees using dated Indian rates
(`src/adaptive_traffic/ui/_india.py`).

### API Server

```bash
make run-dev
# or: uvicorn adaptive_traffic.api.main:app --reload --host 0.0.0.0 --port 8000
```

Docs: `http://localhost:8000/docs`. Metrics (when `PROMETHEUS_ENABLED=true`): `http://localhost:8000/api/v1/health/metrics`.

#### Key Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /api/v1/health` | Health check (`/ready`, `/live`, `/version`, `/metrics` alongside) |
| `GET /api/v1/signals/` | List signal controllers |
| `POST /api/v1/signals/{id}/timing` | Push timing via STMP |
| `GET /api/v1/signals/{id}/health` | SNMP monitoring status |
| `GET /api/v1/signals/{id}/v2x/queue-refinement` | BSM-based queue refinement |
| `POST /api/v1/signals/{id}/v2x/spat` | SPAT transmit |
| `POST /api/v1/detection/detect` | Detect vehicles in image (`/detect/batch`, `/cameras/*` alongside) |
| `POST /api/v1/analytics/forecast` | Traffic forecast |
| `GET /api/v1/analytics/recommendations/{id}` | Timing recommendations |

### Simulations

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

### Closed-Loop, Video Stream, & Calibration (mock STMP by default)

```bash
python scripts/run_closed_loop.py --help
# aim at real hardware: python scripts/run_closed_loop.py --ntcip-ip <controller-ip>

# run on recorded intersection video or RTSP stream (with optional 5s phase-end window)
python scripts/run_video_loop.py --video path/to/clip.mp4 --city mumbai --detection-time 5 --cycle-s 30

# all-in-one test: per-frame counts + greens + report, with a screen to watch it
python scripts/run_video_test.py --video data/video_inputs/clip.mp4 --city mumbai --max-frames 50
# the same run through the UI: pick "Video Test" in the Streamlit sidebar

# score model registries against the 180 labelled TrafficCAM val frames
python scripts/score_registries.py --max-frames 180 --out-json output/video_test/score_full.json

# generate 4-point pixel-to-meter homography + ROI JSON for a junction camera
python scripts/calibrate_junction.py --camera-id cam_1 --direction north --points 420,680 860,680 740,260 540,260 --out configs/calibration_example.json
```

---

## Training Workflow

| Notebook | Purpose |
|----------|---------|
| `notebooks/train_bmd_finale_drive.ipynb` | Canonical finale: 5-epoch polish from loop-8 at lr 0.002, ONNX export, int8 quant, registry packaging |
| `scripts/gpu.py` (agent CLI) | Headless Colab T4 training on the HF notebooks (`train_bmd_finale.ipynb`, `train_bmd_loop.ipynb`): detached jobs, ledgers + heartbeat, session-kept-on-failure salvage, multi-account ADC fallback — see [`docs/GPU_CLI.md`](docs/GPU_CLI.md). Drive-native notebooks stay on the manual browser path (interactive OAuth) |
| `notebooks/train_bmd_loop.ipynb` | 8-loop cumulative chain (`images_000` to `images_007`), 20 + 7x12 epochs from COCO |
| `notebooks/train_trafficcam_loop.ipynb` | TrafficCAM fine-tune (staged candidate, not promoted) |

Flow per loop: prep (COCO to YOLO, PNG to JPG, with per-folder HF-cache purge so multi-folder prep fits a free Colab disk) -> train -> validate on official 10k val -> export ONNX opset17 -> quantize -> package `models/registry/<name>/` (fp32 ONNX + int8 ONNX + metadata JSON) -> update `configs/device.yaml`. Data contract: `docs/DATASET_SPEC.md`. Agent-run jobs go through `scripts/gpu.py` and land ledgers in `evals/results/gpu_jobs/`; promotion gates (`make verify`/`make eval`) are unchanged and manual.

---

## Configuration

Common environment variables (full list in `.env.example`; schema in `src/adaptive_traffic/config/settings.py`):

| Variable | Default | Description |
|----------|---------|-------------|
| `ENVIRONMENT` | `development` | development / staging / production |
| `API_HOST` / `API_PORT` | `0.0.0.0` / `8000` | API server bind |
| `YOLO_MODEL_PATH` | `yolov8n.pt` | Fallback model; registry via `configs/device.yaml` |
| `YOLO_CONFIDENCE_THRESHOLD` | `0.5` | Base confidence (low tier uses 0.45) |
| `CONTROLLER_TYPE` | `dqn` | Legacy selector; canonical path is the policy pipeline |
| `MIN_GREEN_TIME` / `MAX_GREEN_TIME` | `10` / `60` | Signal bounds (city profiles override) |
| `CITY_PROFILE` | `tier2_default` | mumbai / delhi / bangalore / tier2_default |
| `NTCIP_CONTROLLER_IP` / `NTCIP_STMP_PORT` | `127.0.0.1` / `5000` | STMP actuation target |
| `J2735_BSM_PORT` / `J2735_SPAT_PORT` | `1735` / `1736` | V2X receive / transmit |
| `REDIS_URL` | `redis://localhost:6379/0` | Cache connection |
| `DATABASE_URL` | `sqlite+aiosqlite:///./adaptive_traffic.db` | Database URL |

Environment-specific YAML in `configs/`. City JSONs in `config/city_profiles/` (select with `make set-city CITY=mumbai`).

---

## Testing

```bash
make loop-fast   # unit + integration, <30s target
make verify      # full suite + flake8 (pre-push gate)
```

Marker subsets (`-m unit|integration|performance|security`) exist for focused runs; CI runs the full pytest suite, lint and eval matrix (`.github/workflows/ci.yml`). Test conventions and the hand-count ground-truth protocol for queue error: `docs/TESTING_DOCUMENTATION.md`.

---

## Monitoring

- Prometheus scrape: `http://localhost:8000/api/v1/health/metrics` (404 when `PROMETHEUS_ENABLED=false`)
- Phase histograms: `traffic_detect_seconds`, `traffic_estimate_seconds`, `traffic_decide_seconds`, `traffic_actuate_seconds`
- Key signals: average wait, throughput, queue-estimation error, cycle length, detection fps, decide-path p50/p95 (budget: under 10 ms)

---

## Security

- JWT-based API auth (`SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES`)
- Configurable CORS origins; per-endpoint rate limits
- Pydantic schema validation on all inputs
- Bandit is a manual pre-commit hook; no dependency scan runs in CI. Change `SECRET_KEY` before any deployment

---

## Contributing

1. Fork and create a feature branch: `git checkout -b feature/amazing-feature`
2. Run `make loop-fast` early and `make verify` before pushing
3. Follow code standards: Black (line length 100), isort (Black profile), flake8, mypy, Google-style docstrings
4. Update `docs/BENCHMARKS.md` after any `make bench-*` run and `docs/MASTER_PLAN.md` section 7 after any phase
5. Open a Pull Request against `main`

Heavy ML/CV imports (`torch`, `ultralytics`, `onnxruntime`) belong only inside detection adapters. UI/API layers import services and `config.settings` only.

---

## License

Apache License 2.0 - see [LICENSE](LICENSE) for details.

---

## Acknowledgments

- Upstream simulation baseline: [mihir-m-gandhi/Adaptive-Traffic-Signal-Timer](https://github.com/mihir-m-gandhi/Adaptive-Traffic-Signal-Timer) (`Copyright 2020 Mihir Gandhi`, Apache License 2.0)
- Ultralytics YOLOv8 and ONNX Runtime for object detection and edge inference
- FastAPI, Streamlit, PyTorch, OpenCV
- IISc BMD-45 and TrafficCAM dataset providers for training and evaluation data

---

## Support

- Issues: [GitHub Issues](https://github.com/Bobbymkr/Traffic-Signal-Project/issues)
