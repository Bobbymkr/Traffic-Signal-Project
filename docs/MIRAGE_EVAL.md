# Mirage evaluation — Cactus Compute VLM

*Stage 0/1 probe against the existing TrafficCAM validation set. Results are
filled in after the full 180-frame run. This is a lab comparison, not a field
claim.*

## Why this test exists

The canonical YOLOv8n model can emit only six class names. Vehicles outside
that list — tempos, e-rickshaws, pedestrians — cannot be named at all. Mirage
is an open-vocabulary vision model that returns boxes, names, masks, text and
a bounded decision from one image. The test asks whether that helps this
project's counts and green time, measured on the same frames and the same
matcher used for the current model.

## What was tested

| Item | Value |
|------|-------|
| Model | `Cactus-Compute/mirage`, 51.3M parameters, ~22 MB, 2-bit weights |
| Package | `cactus-compute` 4.3.1, installed into the project venv for the probe |
| Modes | `describe()` for boxes and open names; `extract()` for one image-level enum decision |
| Frames | `data/trafficcam/images/val` — 180 frames with YOLO `.txt` labels |
| Telemetry | `CACTUS_TELEMETRY=0` |
| Vendor-reported speed | 74 ms on Galaxy S26 NPU / 107 ms CPU — not measured here |

`extract()` is **not** a per-object classifier. It returns one decision for the
whole image, so it is recorded separately and does not enter the detection
recall table.

## Commands

```bash
# Probe
CACTUS_TELEMETRY=0 .venv\Scripts\python.exe scripts/mirage_probe.py \
  --frames-dir data/trafficcam/images/val \
  --labels-dir data/trafficcam/labels/val \
  --mode both --max-frames 180 --out-dir output/mirage

# Score with the same matcher as the ONNX registries
.venv\Scripts\python.exe scripts/score_registries.py \
  --candidate-jsonl output/mirage/frames.jsonl \
  --candidate-label mirage-describe --ious 0.5 0.6 \
  --out-json output/mirage/score.json
```

## Mapping rules

Mirage boxes use a 0–1000 scale; the probe converts them to original-frame
pixels. Names are mapped to the project's headway keys through an explicit
table in `scripts/mirage_probe.py`:

- car / sedan / hatchback / suv / van → `car`
- motorcycle / motorbike / moto / bike / scooter → `two_wheeler`
- bus / minibus → `bus`
- truck / lcv / tractor → `truck`
- bicycle / cycle → `cycle`
- auto / autorickshaw / e_rickshaw / tempo → `autorickshaw`

**Unknown names are flagged, never silently mapped to `car`.** For the recall
table only the six contract classes are kept; every other object is counted in
`extra_objects` and listed in `summary.json` under `unknown_names`.

## Decision gate

Promotion requires **recall ≥ 0.317** (current best 0.267 + 0.05) at
**precision ≥ 0.90**, or reliable extra vehicle classes with precision ≥ 0.90
and recall no worse than 0.245. Latency must allow a 50-frame UI demo.
Otherwise the result is a documented rejection and the canonical registry is
unchanged.

## Results

Full 180-frame run on this Windows CPU. Ground truth: 5471 labelled vehicles;
Mirage returned 2046 in-contract boxes plus 2202 non-contract objects (trees,
fences, road, signs and similar scene clutter).

| Config | tp | Recall | Precision | Class accuracy | Extra objects |
|--------|---:|-------:|----------:|---------------:|--------------:|
| Mirage `describe`, IoU 0.5 | 985 | 0.180 | 0.481 | 0.629 | 2202 |
| Mirage `describe`, IoU 0.6 | 791 | 0.145 | 0.387 | 0.686 | 2202 |

For comparison, the canonical YOLOv8n at IoU 0.6 scored recall 0.234 /
precision 0.834, and the TrafficCAM candidate at IoU 0.6 scored 0.267 /
0.954 on these same frames. Mirage is below both on recall and far below on
precision. Class accuracy of 0.629 means about one in three geometrically
matched boxes carries the wrong name.

`extract()` is one decision for the whole image, not a per-vehicle result.
Its majority-class agreement with the labelled frames was **0.172**: it
predicted `truck` on 126 of 180 frames while the label majority was `car` on
149. It is not usable for per-approach counting.

Latency measured locally: `describe()` p50 **4970 ms**, p95 **8305 ms**;
`extract()` p50 **3768 ms**, p95 **5939 ms**. The current ONNX detector is
about 100 ms per frame. A 50-frame Video Test run would take roughly four
minutes with Mirage versus a few seconds today.

## Decision

**Rejected for promotion.** The +0.05 recall gate was not met, precision is
far below 0.90, class accuracy is weak, scene clutter floods the result, and
latency is roughly 50× the current detector. The canonical registry and
`device.yaml` are unchanged. `cactus-compute` was installed in the local venv
for the probe only; no dependency was added to `pyproject.toml`.

What is worth keeping: Mirage's open vocabulary names classes the six-class
model cannot. If authority footage shows many tempos or e-rickshaws, a future
test should constrain the output to vehicle-like regions before scoring, or
fine-tune a conventional detector on those classes. Open vocabulary alone did
not produce usable counts here.

## Open questions

- Does Mirage find classes the six-class detector cannot, reliably enough to matter?
- Can its open names be mapped into the headway table without a silent `car` fallback?
- Is the CPU latency acceptable for the Video Test screen on this machine?
- Is the image-level `extract()` decision useful at all for per-approach counting?

## Sources

- https://cactuscompute.com/blog/mirage
- https://cactuscompute.com/blog/structured-perception
- https://huggingface.co/Cactus-Compute/mirage
- https://github.com/cactus-compute/cactus
