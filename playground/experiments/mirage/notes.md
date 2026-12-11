# Mirage notes (human-authored)

This file is the human part of the experiment. Numbers come from
`results/*.json` and the current system snapshot; they are rendered into
`README.md` and must not be typed here.

## Why this was tried

The canonical YOLOv8n model has six fixed class names. Vehicles outside that
list cannot be named at all. Mirage is an open-vocabulary vision model that
returns boxes, names, masks, text and a bounded decision from one image, so it
was worth measuring before accepting the six-class ceiling as permanent.

## What the modes mean

- `describe()` returns boxes and open-vocabulary names. This is the only mode
  that can be compared with our YOLO labels.
- `extract()` returns **one decision for the whole image**, not a per-vehicle
  classifier. It was recorded for information only and does not enter the
  detection recall table.

## Mapping rule

Mirage boxes use a 0–1000 scale; the probe converts them to original-frame
pixels. Names map to headway keys through `playground/shared/aliases.py`:
sedan/taxi/race car/white car → `car`, motorbike/scooter → `two_wheeler`,
cyclist/bicycle → `cycle`, tempo/e-rickshaw/auto → `autorickshaw`.

Unknown names are flagged, never silently mapped to `car`. A silent car
fallback would invent a discharge rate.

## Why it was rejected

The open vocabulary did name vehicle types the canonical model cannot, but the
same freedom let scene clutter (trees, fences, road, signs) into the result.
Grounding was weak, precision collapsed, and local latency was roughly 50× the
current detector. The gate was not met.

## What is worth keeping

If authority footage contains many tempos or e-rickshaws, a future experiment
should constrain the output to vehicle-like regions before scoring, or
fine-tune a conventional detector on those classes. Open vocabulary alone did
not produce usable counts here.

## Sources

- https://cactuscompute.com/blog/mirage
- https://cactuscompute.com/blog/structured-perception
- https://huggingface.co/Cactus-Compute/mirage
- https://github.com/cactus-compute/cactus
