# GPU CLI — agent-driven Colab training (`scripts/gpu.py`)

Run BMD-45 training on a free Colab T4 **without opening Colab in a browser**.
For any agent (OpenCode, Claude Code, Codex, …) working in this repo on Windows.

## When to use what

| Need | Use |
|------|-----|
| Train / fine-tune / validate a model (agent, unattended) | **`scripts/gpu.py`** ← this doc |
| Explore a notebook interactively, eyeball cells | Manual Colab notebook in browser |
| Unit tests, eval, bench on CPU | Local `.venv` (`make loop-fast`, `make verify`, `make eval`) |

**Hard rule: agents do not open Colab manually for training.** If `gpu.py` cannot do
the job, fix `gpu.py` (or record the failure in the job ledger) — do not fall back to
clicking through the Colab UI.

## Prerequisites (one-time)

- Windows host, repo `.venv` present.
- Official Colab CLI: `uv tool install google-colab-cli` — proven on **0.8.1**
  (2026-12-12). Upstream README says Linux/macOS-only; `new/run/exec/download/stop`
  work on Windows today. If an upstream update breaks Windows, pin/downgrade rather
  than rewriting the wrapper.
- One-time OAuth: run `colab sessions` (or `gpu.py doctor`), open the printed URL in
  any browser, approve for the project Google account, paste the authorization code
  back into the terminal. Tokens are stored by the `colab` CLI itself
  (`~/.config/colab-cli/`, keyring) — **never** copy tokens into the repo, ledger
  files, or chat output.
- Optional: `HF_TOKEN` env var in the *notebook's* environment for faster HF downloads
  (anonymous works, slower). The CLI does not read or forward it automatically in v1;
  HF-notebook cells already probe Colab Secrets and fall back gracefully.

Verify anytime:

```powershell
.venv\Scripts\python.exe scripts\gpu.py doctor --json
# {"ok": true, "colab_version": "Version: 0.8.1", "sessions_output": "[colab] No active sessions ..."}
```

Always run `smoke` before the first real job of a session:

```powershell
.venv\Scripts\python.exe scripts\gpu.py smoke --json
# provisions a T4, prints GPU_SMOKE ... Tesla T4, downloads proof zip, stops session, writes ledger
```

## Commands

All commands accept `--json` (agents: **always** pass it and parse the last JSON
object; training progress lines are streamed to stdout before it).

| Command | Purpose |
|---------|---------|
| `doctor --json` | `colab` CLI path/version + auth probe. Warns when version ≠ pinned 0.8.1. Exit 2 if missing/unauthenticated. |
| `smoke [--gpu T4] [--keep-session] [--no-keep-on-failure] --json` | End-to-end proof: new T4 → GPU check script → zip download → stop → ledger. |
| `train --notebook <nb> [--gpu T4] [--set KEY=VALUE …] [--init-weights <pt>] [--out <zip>] [--keep-session] [--no-keep-on-failure] [--allow-drive] [--detach] [--reuse-session] --json` | Full headless training job (below). |
| `status [<job-id>] --json` | No id: ledger list (incl. heartbeat `progress`) + active `colab sessions`. With id: that job's ledger entry. |
| `inspect <nb> --json` | Notebook facts before submitting: injectable params, `drive_mount`, `files_downloads`, SHA-256. |
| `logs --session <name> [-n N] [-o FILE] --json` | Passthrough to `colab log` (session history). |
| `usage --json` | Passthrough to `colab usage` (compute-unit quota). |
| `checkpoint --session <name> [--out <zip>] --json` | Zip newest `last.pt`/`results.csv` found on a kept session and download it (salvage, not auto-resume). |
| `stop --session <name>` | Stop a Colab session; marks matching ledger `stopped`. |
| `promote <job-id> [--anchor 0.8293] [--keep-below 0.8193] [--run-gates] --json` | Stage a done job's zip to `.gpu_jobs/<job>/staging/`, verify SHA-256, extract report mAP50, verdict `PROMOTE_CANDIDATE`/`KEEP_CURRENT`/`UNKNOWN`. **Never touches `models/registry/`.** |

Every command also accepts `--account <name>` (quota fallback across the user's
own free Google accounts — see Phase D below; default is the shared keyring login).

Exit codes: `0` done · `1` job failed (see ledger `error`/`stdout_tail`) · `2` prereq/usage error.

### Examples (this project's canonical jobs)

Loop 1 (from COCO, folder `images_000`, 20 epochs):

```powershell
.venv\Scripts\python.exe scripts\gpu.py train --notebook notebooks/train_bmd_loop.ipynb --set FOLDER=images_000 --set PREV_WEIGHTS=None --set EPOCHS=20 --json
```

Loops 2–8 (cumulative chain; upload previous loop's `best.pt` **and** point the
param at its remote path — `--init-weights` uploads to `/content/<basename>` but does
not set the param for you):

```powershell
.venv\Scripts\python.exe scripts\gpu.py train --notebook notebooks/train_bmd_loop.ipynb --set FOLDER=images_001 --set PREV_WEIGHTS="/content/best_f000.pt" --set EPOCHS=12 --init-weights <path-to-best_f000.pt> --json
```

Finale (5-epoch low-LR polish from loop-8 `best_f007.pt`, full-val report):

```powershell
.venv\Scripts\python.exe scripts\gpu.py train --notebook notebooks/train_bmd_finale.ipynb --set EPOCHS=5 --set LR0=0.002 --set PREV_WEIGHTS="/content/best_f007.pt" --init-weights <path-to-best_f007.pt> --json
```

Long jobs: detach, then poll (the invoking shell is never blocked for hours):

```powershell
.venv\Scripts\python.exe scripts\gpu.py train --detach --name finale-2026 --notebook notebooks/train_bmd_finale.ipynb --set EPOCHS=5 --json
.venv\Scripts\python.exe scripts\gpu.py status finale-2026 --json   # progress: {lines, last_line, updated_at}
# live stdout tail: .gpu_jobs\finale-2026\train.log
```

## How `train` works

1. **Runner generation** — the source notebook is copied to
   `.gpu_jobs/<job-id>/runner.ipynb` (gitignored scratch; never hand-edit it,
   regenerate by re-running `train`):
   - each `--set KEY=VALUE` replaces the `KEY = …` assignment line in a code cell
     (value is a raw Python literal: `EPOCHS=12`, `PREV_WEIGHTS=None`,
     `PREV_WEIGHTS="/content/best.pt"`; a bare non-literal value such as
      `FOLDER=images_000` or an unquoted path — PowerShell strips embedded
      quotes when calling native exes — is auto-quoted as a string). Unknown key → job fails before any GPU
     session starts, listing the problem.
   - `files.download(...)` calls become `print('GPU_FILE', ...)` markers (headless
     exec has no browser download).
   - a cleanup cell (before the first zip-creating cell) deletes stale `/tmp` zips
     so the result cell can't pick up a previous run's pack; a final cell copies
     the newest zip under `/tmp` to `/content/gpu_result.zip` and prints
     `GPU_RESULT_ZIP_OK …`.
   - `--init-weights` basename must match the `PREV_WEIGHTS` param basename when
     both are given — mismatch fails before provisioning.
   - notebooks containing `drive.mount(` are **rejected** unless `--allow-drive`:
     Drive OAuth is interactive. Use the HF notebooks (`train_bmd_loop.ipynb`,
     `train_bmd_finale.ipynb`); the Drive-native finale remains the manual path.
2. **Provision** — advisory `colab usage` precheck (recorded in ledger, non-fatal);
   refuses if a session with the job's name is already active unless
   `--reuse-session` (then the existing VM — and its `/tmp` dataset — is reused;
   pair with `--keep-session` on the previous job). Otherwise
   `colab new -s <job-id> --gpu T4` with automatic **T4 → L4 fallback** on allocation
   failure (attempts recorded in ledger). `--init-weights` uploaded via
   `colab upload` to `/content/<basename>`.
3. **Execute** — `colab exec -f runner.ipynb --timeout 0` (no idle timeout; progress
   streams to your stdout). Streaming writes a **heartbeat** to the ledger at most
   every 5s (`progress: {lines, last_line, updated_at}` — visible via `status`).
   Without `--detach` this call blocks until training finishes — hours for a full
   loop/finale. With **`--detach`** the job runs in a detached child process
   (stdout → `.gpu_jobs/<job-id>/train.log`) and the parent returns immediately
   with `{job_id, pid, log}`; poll with `status`. Job ids carry a random suffix
   (`<kind>-<timestamp>-<6hex>`) so parallel agents can't collide.
4. **Fetch** — `/content/gpu_result.zip` downloaded to
   `notebooks/training_output_zips/<job-id>.zip` (or `--out`), SHA-256 recorded.
5. **Teardown** — session stopped on success unless `--keep-session`. On
   failure the session is **kept by default** (`session_kept: true` in the
   ledger) so you can salvage with `checkpoint`/`logs`/`--reuse-session`
   instead of losing `/tmp` prep; pass `--no-keep-on-failure` to stop anyway.
   Kept sessions are visible in `gpu.py status` / `colab sessions` — stop
   them with `gpu.py stop --session <job-id>` when done.
6. **Ledger** — `evals/results/gpu_jobs/<job-id>.json`:
   `job_id, kind, status (preparing|running|done|failed|stopped), created_at,
   session, gpu, gpu_used, provision_attempts, reused_session, usage_tail,
   notebook, notebook_sha256, fingerprint (notebook+params+init-weights hash),
   params (secret-looking keys redacted), init_weights, init_remote, local_zip,
   sha256, exec_rc, progress {lines, last_line, updated_at}, stdout_tail, error`.

## After a job: promotion (unchanged gates, always manual)

The CLI never touches the registry. On `status: done`:

1. Unzip the pack to a staging dir (not directly over `models/registry/`).
2. Read its report: finale mAP50 vs loop-8 anchor **0.8293** — if finale-only,
   keep the loop-8 registry as winner when mAP50 < **0.8193** (notebook's own rule).
   Loop steer rule: overall within −0.02 of best + auto holding → continue chain.
3. Promote candidate → `models/registry/india-yolov8n-final/` (LFS:
   `model.onnx`, `model-int8.onnx`, `metadata.json` — note int8 was voided
   2026-09-21; follow the current registry state, do not resurrect int8 casually).
4. `make verify` (274 passed baseline), `make eval` (11/11),
   `bench_detect`/`bench_decide` gates per `AGENTS.md`.
5. Update `docs/BENCHMARKS.md` and `docs/MASTER_PLAN.md` §7 status board;
   drop the job zip in `notebooks/training_output_zips/` (already there).

## Failure playbook

| Symptom | Action |
|---------|--------|
| `doctor` exit 2 | Install/re-auth (Prerequisites). Do not start a job. |
| Allocation refused / no T4 capacity | `train` already retries **T4 → L4** automatically (see `provision_attempts`). If both fail: retry later or `--gpu A100` (tier permitting); check `gpu.py usage --json` for quota. |
| `train` exit 2 before session | Bad `--set` key or Drive notebook — fix params/notebook choice (see runner rules). No GPU was consumed. |
| `status: failed`, exec rc≠0 | Read ledger `stdout_tail`; re-run with `--keep-session`, then `colab log -s <job-id>` and `colab download -s <job-id> /content/...` to inspect before `gpu.py stop`. |
| Runtime disconnected mid-train | **No auto-resume.** Salvage: if the session was kept (`--keep-session` / detached+keep), run `gpu.py checkpoint --session <job>` to pull the newest `last.pt`/`results.csv`, then resubmit manually. Otherwise resubmit from scratch. |
| `status` stuck at `running`, no heartbeat update | The detached child or exec died without writing the ledger. Check `.gpu_jobs/<job>/train.log`, `colab sessions`, then `gpu.py stop --session <job>` to clear the leak before resubmitting. |
| `GPU_RESULT_ZIP_MISSING` | Notebook died before packaging, or zip landed outside `/tmp`. Inspect with `--keep-session` + `colab ls -s <job-id> /tmp`. |
| Token expired | Re-run the one-time OAuth (Prerequisites). Never paste tokens into issues/chat. |

## Agent contract (all harnesses)

- Always `--json`; parse `job_id`, `status`, `local_zip`, `sha256`, `error`.
- Run `doctor`, then `smoke`, before the first `train` in a session.
- One T4 job at a time (free quota). Never parallel `train` invocations.
- Report back: job id, ledger path, zip path + SHA-256, final mAP line from the pack
  report, and GPU type from stdout (`GPU_SMOKE … Tesla T4` / session logs).
- Never edit `.gpu_jobs/<id>/runner.ipynb` by hand; change `--set`/notebook and resubmit.
- Never commit `.gpu_jobs/`, tokens, or `*.pt` uploads; ledgers under
  `evals/results/gpu_jobs/` are the committed evidence.
- Automation level today (~85/100): provisioning (with T4→L4 retry), params,
  exec, fetch, teardown, ledger + heartbeat are fully automatic; `--detach`
  makes multi-hour jobs pollable. Still **not** implemented: automatic
  checkpoint-resume (checkpoint fetch is manual salvage), dataset prep cache
  across jobs (mitigated by `--reuse-session`), and a second backend adapter
  (see Phase D — port + spike done, adapter deliberately not built).

## Phase D — backend port, account fallback, MCP hedge

- **Port:** all `colab` calls go through `ColabBackend` (`BACKENDS = {"colab": …}`):
  `provision / exec_file / run_script / upload / download / stop / sessions /
  usage / log`. A future Kaggle/Modal/MCP adapter implements this surface;
  commands must not call the `colab` binary directly.
- **Fallback = the user's other free Google accounts (no paid compute).**
  The official CLI's OAuth2 login has a *single* shared keyring slot, so
  multi-account works via ADC profiles instead: `--account <name>` passes
  `--auth adc` and sets `GOOGLE_APPLICATION_CREDENTIALS` to
  `~/.config/colab-cli/accounts/<name>.json` (override dir: `GPU_ACCOUNTS_DIR`).
  Create each profile once (recipe proven 2026-12-14 on the gpu2 account):
  1. `gcloud auth application-default login --disable-quota-project --scopes=openid,https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/userinfo.email,https://www.googleapis.com/auth/colaboratory`
     — `userinfo.email` is **required by the Colab session backend** (colab-cli
     `auth.py`); cloud-platform+colaboratory alone gets Tunnel API `Unauthorized`.
  2. The account needs a GCP project with the **Colaboratory API enabled**,
     pinned on the ADC: `gcloud auth application-default set-quota-project <id>`
     (create a free project in the console if the account has none). Without it
     the Public API rejects ADC tokens; with it both APIs pass
     (`colab --auth adc test-public-api` → Public OK, Tunnel OK).
  3. Copy the ADC JSON to the profile path. Verify with
  `gpu.py doctor --account <name> --json` (`ok: true`) and check remaining quota
  with `gpu.py usage --account <name> --json` **before** rotating to it when the
  primary account is exhausted. Missing profile file fails fast with these
  instructions — it never silently falls back to the primary account.
  Note: with ADC the browser that opens for consent may be the *default*
  profile — make sure the intended account is the one approved
  (`colab --auth adc whoami` shows the ADC email).
- **MCP spike (2026-12-12, done):** `https://colaboratory.googleapis.com/mcp`
  `initialize` + `tools/list` work from pure Python on Windows (stateless, no
  session id), and the colab-CLI keyring token refreshes fine. `tools/call`
  (`list_runtimes`) is blocked on one thing: it requires a **user-owned GCP
  quota project** (`quota_project_id` + `X-Goog-User-Project` header); the
  bundled `colab-cli` project is not visible to the user account
  ("Project 'projects/colab-cli' not found"). Hedge is ready to build once the
  user creates/selects a free GCP project for that purpose — do not build the
  MCP backend until a trigger fires (Windows breakage in the CLI, or sustained
  allocation failures) *and* that project exists.
- **Version updates are manual-approval:** pinned `0.8.1` (proven on Windows).
  `doctor` warns on drift. Bump procedure: install candidate version → `smoke`
  canary → update `PINNED_COLAB_VERSION` + this doc in the same change.

## Phase E — promote (staging + diff only)

`gpu.py promote <job-id>` unzips a `done` job to
`.gpu_jobs/<job-id>/staging/`, verifies the zip SHA-256 against the ledger,
extracts mAP50 from the pack report, and prints a verdict vs anchor
(defaults: anchor 0.8293, keep-current below 0.8193 — override per job for
loops). `--run-gates` additionally runs the full pytest verify and records the
result. It **never** modifies `models/registry/` — registry swap, `make eval`,
and BENCHMARKS/MASTER_PLAN updates remain the human/agent promotion step above.
