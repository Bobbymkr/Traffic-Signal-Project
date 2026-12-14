# Role Doc 3: Report the Numbers

*Owner: Neha*
*For: Analytics Engineer, Data Quality Analyst, Dashboard Engineer*
*Read time: about 8 minutes*
*Numbers as of 27 Nov 2026*

---

## 0. How to use this doc

1. Read Part 1 first. It explains the whole project in ten lines.
2. Find your role in Part 5. Read that chapter.
3. Do the five steps in Part 7 during your first week.

The chapters are in work order: define the number, label it, draw it.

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

**This doc covers Part 3.**

Part 3 is the window. People outside the team do not read code. They read the dashboard. If the window is wrong, the work looks wrong, even when it is good.

---

## 3. The proof rule

Every number in this project gets one of three labels.

- **MEASURED** - read from a file on this computer today. Example: 0.8477.
- **ILLUSTRATION** - a model or a guess. It is not measured.
- **SPEC** - a plan. It does not exist yet.

Two more rules:

- A number with no file and no date is not proof.
- A failed test is written down. It is not deleted.

Part 3 is where these labels live. You are the last line of defence before a number reaches a reviewer.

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
| Fact | A number read from a file, not typed by hand. |
| Fallback | An older saved value, used only if the file is missing. |
| Chip | A small label on the screen that says MEASURED, ILLUSTRATION, or SPEC. |

---

## 5. Your role

### 5.1 Analytics Engineer (role 7)

**Your job in one sentence:** You give every number on the screen one definition, read from a file.

**What you own**

- `src/adaptive_traffic/ui/_facts.py`: model and evaluation facts.
- `src/adaptive_traffic/ui/_india.py`: prices, rates, and units.
- `src/adaptive_traffic/ui/_api_routes.py`: the list of API routes.

**What you make**

- A facts function that reads the registry metadata and the newest scorecard.
- A dated rate table with a source comment next to each number.
- A fallback with a date, used only if a file is missing.

**How we know it is good**

- No page contains a typed number. Every number comes from a facts function.
- If a file is missing, the value falls back to a dated value. It never falls back to a guess.
- Today the facts read 0.8477 for mAP50, 11/11 wins, and 0.096 ms worst latency.

**Who gives you work, and who takes it**

- In: scorecards and registry metadata from Part 2.
- Out: facts for the Data Quality Analyst and the Dashboard Engineer.

**Read these first**

1. `src/adaptive_traffic/ui/_facts.py`.
2. `src/adaptive_traffic/ui/_india.py`.
3. `tests/unit/test_ui_api_routes.py`.

**You do not need to know**

- Page layout or styling.
- How the model was trained.
- How the evaluation runs.

**Three mistakes we already made**

1. The screen once showed "94.2% System Accuracy" with no source. It was deleted. If you cannot name the file, do not show the number.
2. Rates had no date. Now every rate carries `AS_OF` and a source comment.
3. Per junction volumes are still constants scaled by the traffic input. This is marked as a shortcut with an upgrade path, not presented as a measurement.

---

### 5.2 Data Quality Analyst (role 8)

**Your job in one sentence:** You label every number as real, modelled, or plan.

**What you own**

- The three labels: MEASURED, ILLUSTRATION, SPEC.
- The no dollars and no gallons test.
- The dated assumptions behind modelled numbers.

**What you make**

- A chip on every block that shows a number.
- A test that fails if a fake number returns.
- A plain sentence for every assumption, for example the value of time.

**How we know it is good**

- Every number on screen has a label.
- Only litres, rupees, and tonnes. No dollars. No gallons.
- Contrast is readable, and the screen has no emoji.
- `tests/unit/test_ui_india_costs.py` passes.

Today's dated rates, from `ui/_india.py`:

- Petrol and diesel per litre, 21 Oct 2026: Mumbai 111.21 and 97.83, Delhi 102.12 and 95.20, Bangalore 111.68 and 99.56, Surat 101.82 and 97.95.
- 1 US dollar = 94.77 Indian rupees.
- Carbon: 8,150 rupees per tonne, from the IISD social cost figure.
- Value of time: 100 rupees per vehicle hour. This is a stated assumption, not a cited figure.

**Who gives you work, and who takes it**

- In: facts from the Analytics Engineer.
- Out: a claim a reviewer can check, and a test that keeps it true.

**Read these first**

1. `src/adaptive_traffic/ui/theme.py`, the `tagline`, `chip`, and `banner` helpers.
2. `tests/unit/test_ui_india_costs.py`.
3. `src/adaptive_traffic/ui/_india.py`.
4. `docs/MASTER_PLAN.md` section 7, row U.

**You do not need to know**

- How the evaluation runs.
- How the model is trained.
- Page layout details.

**Three mistakes we already made**

1. Stacked bar charts suggested precision that did not exist. They were removed.
2. A car count was 100 times too high. Check the unit before you check the font.
3. A "42%" prediction had no model behind it. It was removed.

---

### 5.3 Dashboard Engineer (role 9)

**Your job in one sentence:** You build the pages and charts from the facts and the labels.

**What you own**

- `src/adaptive_traffic/ui/views/`: 6 pages and 9 tabs.
- `src/adaptive_traffic/ui/app.py`: the sidebar and the page switch.
- `src/adaptive_traffic/ui/theme.py`: one palette, one set of cards, one set of icons.

**What you make**

- A page that renders.
- A check in a browser after the change.

**How we know it is good**

- 6 pages and 9 tabs, as listed in `app.py`.
- The server is restarted after an edit, then the page is checked in a browser.
- Views import services and config only. They never import engine internals.
- 35 API routes are listed and served.

**Who gives you work, and who takes it**

- In: facts and labels from the other two roles.
- Out: the screen a reviewer sees.

**Read these first**

1. `src/adaptive_traffic/ui/app.py`.
2. `src/adaptive_traffic/ui/views/overview.py`.
3. `src/adaptive_traffic/ui/theme.py`.
4. `src/adaptive_traffic/ui/views/live_demo.py`.

**You do not need to know**

- Training.
- NTCIP or signal controllers.
- Evaluation internals.

**Three mistakes we already made**

1. The file watcher misses edits. Restart the server, then check the page.
2. A bare `streamlit` command uses the system install and fails to import the package. Use `python -m streamlit run src/adaptive_traffic/ui/app.py --server.port 8503`.
3. The live demo mixed simulated data and real data on one screen. It was split into two parts: a simulated junction, and a real pipeline run.

---

## 6. How these three roles work together

```
Analytics Engineer        Data Quality Analyst        Dashboard Engineer
     |                            |                        |
     |  facts from files          |                        |
     +--------------------------->|                        |
     |                            |  label each number     |
     |                            |  MEASURED / ILLUS / SPEC
     |                            +----------------------->|
     |                            |                        |  draw the page
     |                            |                        |  restart + check
     |<---------------------------+------------------------+
     |  a reviewer asks a question about a number          |
```

In plain words: Analytics finds the number, Quality labels it, Dashboard draws it. A reviewer can then follow any number back to a file.

---

## 7. Your first week

1. Open `src/adaptive_traffic/ui/_facts.py` and find `get_model_facts`.
2. Find one MEASURED chip in a view.
3. Run the India cost test: `python -m pytest tests/unit/test_ui_india_costs.py -q`.
4. Start the dashboard: `python -m streamlit run src/adaptive_traffic/ui/app.py --server.port 8503`.
5. Click one page, then find the source file for that page in `ui/views/`.

On Windows, use `.venv\Scripts\python.exe` in place of `python`.

---

## 8. Who to ask

- "Where does this number come from?" -> Analytics Engineer.
- "Is this label right?" -> Data Quality Analyst.
- "Why is the page broken?" -> Dashboard Engineer.

---

*v1 - 27 Nov 2026 - Part 3 of 3 - Re-check the numbers before quoting them.*
