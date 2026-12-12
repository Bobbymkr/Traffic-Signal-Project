# Role Doc 2: Build and Ship the Model

*Owner: Heet*
*For: Data Engineer, Computer Vision Engineer, MLOps / Release Engineer*
*Read time: about 8 minutes*
*Numbers as of 27 Nov 2026*

---

## 0. How to use this doc

1. Read Part 1 first. It explains the whole project in ten lines.
2. Find your role in Part 5. Read that chapter.
3. Do the five steps in Part 7 during your first week.

The chapters are in work order: data first, then training, then shipping. Your role number is in the chapter title.

---

## 1. The project in 10 lines

1. A camera watches a road at a traffic signal.
2. A model finds the vehicles in each picture.
3. The system estimates how many vehicles are waiting.
4. It changes the green light time using that estimate.
5. A normal signal uses a fixed timer instead.
6. We run the same road twice, once with each signal, and compare.
7. Our signal makes people wait less. This is measured, not assumed.
8. A dashboard shows the numbers to a reviewer.
9. The model must run on a cheap computer, not a big server.
10. It is built for Indian roads: mixed vehicles, rain, and 3, 4, and 5 way junctions.

---

## 2. The three parts of the work

| Part | The question it answers | Roles |
|---|---|---|
| 1. Decide and check | Is it good? How do we know? | 1, 2, 4 |
| 2. Build and ship the model | Can it find vehicles? Does it run? | 3, 5, 6 |
| 3. Report the numbers | Is the screen honest? | 7, 8, 9 |

**This doc covers Part 2.**

Part 2 is a small assembly line. Data comes in at one end. A model file comes out at the other end, ready to run on a cheap computer at a junction.

---

## 3. The proof rule

Every number in this project gets one of three labels.

- **MEASURED** - read from a file on this computer today. Example: 0.8477.
- **ILLUSTRATION** - a model or a guess. It is not measured.
- **SPEC** - a plan. It does not exist yet.

Two more rules:

- A number with no file and no date is not proof.
- A failed test is written down. It is not deleted.

Part 2 needs this rule most. A model can look good on a small test and fail on a real road. The label tells the reader which one they are looking at.

---

## 4. Words you will see

| Word | What it means |
|---|---|
| Model | A program that learned from examples. |
| Training | Showing the model many labelled pictures so it learns. |
| mAP50 | A score from 0 to 1. It says how often the model finds the right vehicle in the right place. |
| Benchmark | A timed test. It gives a speed number. |
| Scorecard | A file with the result of one full test run. |
| Gate | A check that must pass before we continue. |
| Registry | The folder that holds the final model file and its label. |
| Edge device | A small, cheap computer at the junction. |
| ONNX | A file format for models. Many devices can read it. |
| Dashboard | The screen that shows numbers to people. |
| Simulator | A program that moves pretend vehicles on a pretend road. |
| Scenario | One setup for the simulator. Example: 4 way junction, clear weather. |
| Baseline | The simple thing we compare against. Here it is a fixed timer. |
| Latency | How long one step takes, in milliseconds. |

Three extra words for this doc:

| Word | What it means |
|---|---|
| Label | A text file that says where each vehicle is in a picture. |
| Weights | The numbers inside a model. Training changes them. |
| Quantization | Making a model smaller and faster by using less precise numbers. |

---

## 5. Your role

### 5.1 Data Engineer (role 6)

**Your job in one sentence:** You turn raw pictures and labels into one clean dataset.

**What you own**

- The dataset contract in `docs/DATASET_SPEC.md`.
- `scripts/prepare_dataset.py`: the converter and the checker.
- The eight folder conversion.
- The official validation split.

**What you make**

- `images/train`, `images/val`, `images/test`.
- `labels/train`, `labels/val`, `labels/test`.
- `data.yaml`, the file that tells the trainer where things are.
- About 200 calibration frames, used later to shrink the model.

**How we know it is good**

- The checker passes: run it with `--check`.
- Class ids are 0 to 5, exactly: car, motorcycle, bus, truck, bicycle, auto.
- Validation is the official 10,000 image set. It is never a random split.

**Who gives you work, and who takes it**

- In: footage and boxes from the authorities.
- Out: clean folders for the Computer Vision Engineer.

**Read these first**

1. `docs/DATASET_SPEC.md`.
2. `scripts/prepare_dataset.py`.
3. `tests/unit/test_prepare_dataset.py`.

**You do not need to know**

- mAP50 or any model score.
- ONNX or model export.
- The dashboard.

**Three mistakes we already made**

1. Some sources ship only train and test, with no validation folder. The contract falls back to test. Know which case you have before you trust a score.
2. `path:` in `data.yaml` must be absolute. The trainer resolves a relative path against the current folder, not the file's folder.
3. The source data was 153 GB of PNG files. It needed a chunked convert to fit the disk. Plan for disk space before you start.

---

### 5.2 Computer Vision Engineer (role 5)

**Your job in one sentence:** You train the model that finds the vehicles, then export it.

**What you own**

- The eight loop training chain.
- The final polish run.
- Per class scores.
- The ONNX export.

**What you make**

- Best weights after each loop, for example `best_f007.pt`.
- `model.onnx`, the file other machines can read.
- `metadata.json`, the label for the model.
- A scorecard for the final run.

**How we know it is good**

- 0.8477 on the full 10,000 image validation set.
- No class goes backwards from one loop to the next.
- Bicycle is the weak class at 0.6859. It is reported as weak, not hidden.

The training path today: eight loops went from 0.7949 to 0.8293, then five polish epochs reached 0.8477.

Per class: car 0.9189, auto 0.9171, motorcycle 0.8887, bus 0.846, truck 0.8294, bicycle 0.6859.

**Who gives you work, and who takes it**

- In: clean folders from the Data Engineer.
- Out: model files for the MLOps / Release Engineer.

**Read these first**

1. `notebooks/train_bmd_loop.ipynb`.
2. `notebooks/train_bmd_finale_drive.ipynb`.
3. The detection rows in `docs/BENCHMARKS.md`.

**You do not need to know**

- The dashboard.
- NTCIP or signal controllers.
- How the evaluation compares timers.

**Three mistakes we already made**

1. The small int8 model gave all zero scores on real frames. It was voided on 21 Sep 2026. The fp32 file ships instead.
2. Synthetic drawings gave zero detections. Drawings are not proof. Real camera frames are proof.
3. A pilot showed 0.98, but it used a small validation set with only three classes. The real number is 0.8477 on the full set. Always say which validation set a score used.

---

### 5.3 MLOps / Release Engineer (role 3)

**Your job in one sentence:** You keep the model file, its label, and the commands that check it.

**What you own**

- `models/registry/india-yolov8n-final/`.
- `metadata.json`, the file that describes the model.
- `configs/device.yaml`, which picks a model for each hardware tier.
- The Makefile gates.
- Large file storage.

**What you make**

- A registry folder with the model and its metadata.
- A tier entry, so a device can find the right file.
- A passing `make verify`.

**How we know it is good**

- The metadata matches the scorecard. Same mAP50, same classes, same date.
- `git lfs ls-files` shows 2 tracked model files.
- The low tier points at `models/registry/india-yolov8n-final`.

Today the low tier uses ONNX with fp32, at 5.1 to 8.2 frames per second on CPU. The int8 file is staged but not used, because of the zero score bug above.

**Who gives you work, and who takes it**

- In: the ONNX file and metadata from the Computer Vision Engineer.
- Out: a file the detector loads, and a tier that the device picks at start.

**Read these first**

1. `models/registry/india-yolov8n-final/metadata.json`.
2. `configs/device.yaml`.
3. `Makefile`.
4. `docs/device-tiers.md`.

**You do not need to know**

- How training works.
- How the screen looks.
- How the signal timing is decided.

**Three mistakes we already made**

1. The metadata once said int8 ships when fp32 did. The file is the truth. Fix the file before you fix the story.
2. A mid and high tier pointed at a `yolov8s` file that never existed. Every tier must resolve to a real file.
3. Model files are ignored by git, except the registry. Do not commit weights anywhere else.

---

## 6. How these three roles work together

```
Data Engineer            Computer Vision Engineer        MLOps / Release
     |                            |                        |
     |  clean folders             |                        |
     +--------------------------->|                        |
     |                            |  train, score, export  |
     |                            |  model.onnx            |
     |                            +----------------------->|
     |                            |                        |  label + tier
     |                            |                        |  device.yaml
     |                            |                        |  picks the file
     |                            |                        |  make verify
```

In plain words: Data cleans, Vision trains, MLOps ships. If MLOps cannot find the file, nothing runs, no matter how good the model is.

---

## 7. Your first week

1. Run the dataset checker on a small folder: `python scripts/prepare_dataset.py --check`.
2. Open `models/registry/india-yolov8n-final/metadata.json` and read `metrics`.
3. Find one detection row in `docs/BENCHMARKS.md`.
4. Open `configs/device.yaml` and find the `low` tier.
5. Run `git lfs ls-files` and count the lines.

On Windows without `make`, use the project Python in `.venv`.

---

## 8. Who to ask

- "Is the data clean?" -> Data Engineer.
- "Why is this class weak?" -> Computer Vision Engineer.
- "Which file runs on this box?" -> MLOps / Release Engineer.

---

*v1 - 27 Nov 2026 - Part 2 of 3 - Re-check the numbers before quoting them.*
