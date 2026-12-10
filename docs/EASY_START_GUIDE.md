# Easy Start — test your own video

This page shows how to run the whole system on one video.
You do not need to change any code.

## What the system does

1. It reads your video, one picture at a time.
2. It finds vehicles and says what each one is (car, bike, bus, truck, cycle, auto).
3. It counts the vehicles waiting near the stop line.
4. It uses those counts to choose green seconds for each group of roads.
5. It tries to send that plan to a signal controller. In a test, the controller is a fake one, so nothing real changes.
6. It saves a report you can show.

## Step 1 — Put your video in the project

Make this folder if it is not there:

`data/video_inputs/`

Copy your video there. `.mp4`, `.avi`, `.mkv` and `.mov` work.
You can also type any path to a video that is inside the project.

## Step 2 — Start the screen

From the project folder, run:

`.venv\Scripts\python.exe -m streamlit run src/adaptive_traffic/ui/app.py --server.port 8503`

Open the address shown in the terminal (usually `http://localhost:8503`).

If `.venv` is missing, create it first:

```bash
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
```

## Step 3 — Use the Video Test screen

In the left menu, choose **Video Test**.

1. Pick your video from the list.
2. Pick the city. This sets the minimum and maximum green seconds.
3. Choose how many frames to process. 50 is a good start.
4. Press **Run video**.

The screen refreshes every second. You will see three things at once:

- **Camera view** — the latest picture with blue boxes around vehicles.
- **Green plan** — a bar showing the real green, yellow and all-red seconds.
- **See / Count / Signal** — three numbers at the top, with the time each step took.

Two views are available:

- **Present** — big picture and big numbers. Use this when showing someone.
- **Operator** — adds a table of the last 10 frames, latencies, and download buttons.

The boxes are coloured by vehicle type, and a small legend shows the count for each type.
The letters N, S, W and E on the picture mark the four zones the estimator used; without
calibration they are an illustration, not real road geometry. The green bar names the road
groups (for example `N+S`) and shows the approved plan as a dashed band underneath. Open
**How this green was made** to see the arithmetic behind the seconds.

If the bar looks faded, the plan was **held**. The system did not write it.
The line under the bar says why. This is on purpose: a blind camera or a changed plan does not get written.

## Step 4 — Get the results

All results are in `output/video_test/ui_run/`:

| File | What it is |
|---|---|
| `latest.jpg` | last picture with detection boxes |
| `frames.jsonl` | one line per frame: counts, green seconds, write result |
| `summary.json` | totals and average step times |
| `report.md` | one-page report you can show or print |

In Operator view you can download these files with buttons, click a frame row to open that
frame's details, and review the last five runs. Advanced detection settings live in the
**Detection settings (operator layer)** panel; Present hides them.

## Run without the screen

You can do the same thing in a terminal:

```bash
.venv\Scripts\python.exe scripts/run_video_test.py --video data/video_inputs/clip.mp4 --city mumbai --max-frames 50
```

Add `--out-dir path/to/folder` to choose where results go.

## Hand counts and camera calibration

Two extra inputs can be added later:

- **Camera calibration JSON** — tells the system the real road geometry. Without it, direction comes from the picture position (top = north, bottom = south, left = west, right = east). This can give wrong counts for an unusual camera angle.
- **Hand-count CSV** — a file with headers `frame,count`. It lets the system check the queue counts. Without it, the report says **not checked** and makes no accuracy claim.
- **YOLO label folder** — `.txt` files with `class cx cy w h` rows. The first label belongs to the first processed frame, the second to the second, and so on. The report then shows detection recall. Without it the detection check says "not checked".

All five boxes are under **Detection settings, calibration and hand counts** in the screen.

The **Model** choice lets you try the TrafficCAM fine-tune on flyover footage. The device default stays the canonical model. **Box overlap limit** controls how many close vehicles survive; 0.6 finds more bikes in crowded frames than the old 0.45. **Tile grid** looks at the road in smaller, zoomed pieces: it finds more vehicles but makes more mistakes and runs about five times slower, so leave it at 1 unless a normal run misses too many. **Merge a second model** runs both models together; on the labelled set it did not beat the TrafficCAM model alone, so it is off by default. The report records every setting used.

**Why some vehicles are missed:** the model knows six classes, has no travel-direction output, and on the sample flyover clip finds about a quarter of the labelled vehicles. What was fixed, what was decided, the measured before/after numbers and what is still open are in `VIDEO_TEST_DECISION_RECORD.md`. A demo number is not proof of accuracy until the authority hand counts are supplied.

## Common problems

| Problem | What to do |
|---|---|
| "No video found" | Put the file in `data/video_inputs/` or type a path inside the project. |
| "detector unavailable" | The model files are missing. Check `models/registry/india-yolov8n-final/`. |
| "0 vehicles seen" | The model may be blind on that footage. Try real traffic video, not a rendered film. The system holds the plan instead of guessing. |
| Screen shows old numbers | Stop the run and press Run video again. Files are cleared at the start of each run. |
| Screen does not update | Restart the Streamlit server. The file watcher misses edits to UI files. |
