# Role Doc 1: Decide and Check

*Owner: Kunj*
*For: Staff / Principal Engineer, ML Evaluation Engineer, QA Engineer*
*Read time: about 8 minutes*
*Numbers as of 27 Nov 2026*

---

## 0. How to use this doc

1. Read Part 1 first. It explains the whole project in ten lines.
2. Find your role in Part 5. Read that chapter.
3. Do the five steps in Part 7 during your first week.

You do not need to read the other two role docs. Everything you need is here.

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

**This doc covers Part 1.**

The three parts form a loop. Part 1 asks a question, Part 2 builds something, Part 3 shows the result, and the result goes back to Part 1 for the next question.

---

## 3. The proof rule

Every number in this project gets one of three labels.

- **MEASURED** - read from a file on this computer today. Example: 0.8477.
- **ILLUSTRATION** - a model or a guess. It is not measured.
- **SPEC** - a plan. It does not exist yet.

Two more rules:

- A number with no file and no date is not proof.
- A failed test is written down. It is not deleted.

These rules exist because the project once showed a "94.2% System Accuracy" figure with no source behind it. It was removed. The labels stop that from happening again.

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

---

## 5. Your role

### 5.1 Staff / Principal Engineer

**Your job in one sentence:** You choose what we build next and write down why.

**What you own**

- The ten locked decisions, D1 to D10, in `docs/MASTER_PLAN.md` section 2.
- The phase status board in `docs/MASTER_PLAN.md` section 7.
- The success criteria in section 5 and the out of scope list in section 6.
- The change log in section 8.

**What you make**

- A decision row with a reason, not just a choice.
- A phase row with a status, a date, and a checkpoint file.
- A change log line that says what changed and when.

**How we know it is good**

- Every PASS row has a checkpoint file in `checkpoints/` and a number.
- A decision does not contradict the code. If it does, one of them is wrong.
- The board matches the checkpoints. This parity is checked, because it broke before.

**Who gives you work, and who takes it**

- In: numbers and failures from the Evaluation Engineer and QA.
- Out: the next phase, and the rule that everyone follows.

**Read these first**

1. `docs/MASTER_PLAN.md` sections 2, 4, 7.
2. `docs/BENCHMARKS.md`.
3. `evals/results/` (the newest scorecard).

**You do not need to know**

- How YOLO training works.
- How the dashboard is styled.
- How NTCIP talks to a real signal controller.

**Three mistakes we already made**

1. A phase row said PASS but no checkpoint file existed. The table and the checkpoint files are now checked against each other.
2. The small int8 model was called a win before a quality test ran. It was voided on 21 Sep 2026. A speed win is not a quality win.
3. "Fast" was claimed with no dated benchmark row. Now every speed claim points at a row in `docs/BENCHMARKS.md`.

---

### 5.2 ML Evaluation Engineer

**Your job in one sentence:** You run the same road twice, once with our timer and once with a fixed timer, and write the numbers.

**What you own**

- `configs/evals/scenarios.yaml`: 11 scenes, plus 15 scenes for Surat.
- `evals/runner.py`: the code that runs each scene in both modes.
- `evals/results/`: one scorecard file per run.

**What you make**

- A scorecard file with:
  - total wall time,
  - adaptive and fixed results for each scene,
  - average waiting time,
  - vehicles per hour,
  - win percent,
  - decision latency at p50 and p95.

**How we know it is good**

- 11 of 11 scenes win today, and 15 of 15 for Surat.
- The worst decision latency is 0.096 ms, far under the 10 ms budget.
- The seed is 42, so a rerun gives the same answer.
- The wall time today is 11.69 s.

**Who gives you work, and who takes it**

- In: a question from the Staff Engineer, such as "does this still win in rain?"
- Out: numbers for the Staff Engineer and for the dashboard team.

**Read these first**

1. `evals/runner.py`.
2. `configs/evals/scenarios.yaml`.
3. The newest file in `evals/results/`.
4. `docs/BENCHMARKS.md`.

**You do not need to know**

- How the model was trained.
- How the screen looks.
- How the signal controller is wired.

**Three mistakes we already made**

1. Incident scenes are approximations, not real field events. They are labelled `synthetic-approx`. Keep that label, even when the number looks good.
2. One change made the signal order worse. It was accepted and written into `docs/BENCHMARKS.md` with a reason. It was not hidden.
3. An old scorecard was quoted as fresh. Always read the file date before you quote a number.

---

### 5.3 QA Engineer

**Your job in one sentence:** You keep the tests green and fast, so a broken change cannot ship.

**What you own**

- `tests/unit` and `tests/integration`.
- The split between the fast check and the full check.
- A new test every time a real bug is found.

**What you make**

- A green run.
- A test that holds a bug down, so it cannot come back.

**How we know it is good**

- `loop-fast` is 115 passed, 1 skipped, in 19.7 s. The target is under 30 s.
- `verify` is 122 passed, 1 skipped, in 32.2 s.
- Lint is clean.

Why 115 and 122 are both correct: `loop-fast` runs only unit and integration tests. `verify` runs every test, including performance and security. It is not a typo.

**Who gives you work, and who takes it**

- In: every change from every role.
- Out: a pass or a fail. A fail blocks the word "done".

**Read these first**

1. `Makefile`, targets `loop-fast` and `verify`.
2. `tests/unit/test_eval_runner.py`.
3. `tests/unit/test_ui_api_routes.py`.

**You do not need to know**

- Model accuracy details.
- Dashboard wording.
- Hardware wiring.

**Three mistakes we already made**

1. Three old test runners were deleted on purpose. Do not bring them back. One entry point is the rule.
2. A bug came back because no test held it: the model sent boxes in the wrong format, so queues were silently empty. It is now locked by a test.
3. The API route table drifted from the real app. The test now checks both directions: every route served is listed, and every route listed is served.

---

## 6. How these three roles work together

```
Staff Engineer            ML Evaluation Engineer        QA Engineer
     |                            |                        |
     |  asks a question           |                        |
     +--------------------------->|                        |
     |                            |  runs adaptive vs fixed|
     |                            |  writes a scorecard    |
     |<---------------------------+                        |
     |  reads the number          |                        |
     |                            |                        |
     |  changes a decision -------+--- every change ------->|
     |                            |                        | runs the tests
     |                            |                        | pass or fail
     |<-----------------------------------------------------+
                                                          
```

In plain words: Staff asks, Evaluation measures, QA guards. A fail from QA stops the loop before a decision is marked done.

---

## 7. Your first week

Do these five steps. They work for all three roles.

1. Run the fast check: `make loop-fast`. Read the last line.
2. Open the newest file in `evals/results/` and find `delta_wait_pct`.
3. Open `docs/MASTER_PLAN.md` section 7 and find one PASS row.
4. Find the checkpoint file for that row in `checkpoints/`.
5. Open `docs/BENCHMARKS.md` and find one row that records a failure.

On Windows without `make`, run the command inside the Makefile target directly with the project Python.

---

## 8. Who to ask

- "What should we build next?" -> Staff / Principal Engineer.
- "Is this number real?" -> ML Evaluation Engineer.
- "Why is the test red?" -> QA Engineer.

---

*v1 - 27 Nov 2026 - Part 1 of 3 - Re-check the numbers before quoting them.*
