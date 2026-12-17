"""Internal GPU CLI: run training on free Colab T4 from Windows, agent-first.

Wraps Google's official `colab` CLI (https://github.com/googlecolab/google-colab-cli),
which is documented Linux/macOS-only but works on Windows for new/run/exec/download/stop.
The browser is never opened during a job; OAuth is a one-time `colab sessions` login.

  python scripts/gpu.py doctor --json
  python scripts/gpu.py smoke --json
  python scripts/gpu.py train --notebook notebooks/train_bmd_finale.ipynb --set EPOCHS=5 --json
  python scripts/gpu.py train --notebook notebooks/train_bmd_loop.ipynb --set FOLDER=images_000 --set EPOCHS=20 --set PREV_WEIGHTS=None --init-weights path/to/best.pt
  python scripts/gpu.py status [<job-id>] --json
  python scripts/gpu.py stop --session <name>

Jobs write a ledger entry to evals/results/gpu_jobs/<job-id>.json and the
result zip to notebooks/training_output_zips/<job-id>.zip. Promotion gates
(make verify / make eval) are unchanged and separate.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER_DIR = ROOT / "evals" / "results" / "gpu_jobs"
ZIP_DIR = ROOT / "notebooks" / "training_output_zips"
WORK_DIR = ROOT / ".gpu_jobs"
REMOTE_RESULT = "/content/gpu_result.zip"
PINNED_COLAB_VERSION = "0.8.1"  # version proven on Windows; doctor warns on drift
HEARTBEAT_SECONDS = 30.0  # ledger progress write interval even during silent stretches
_SECRET_KEY = re.compile(r"(_TOKEN|_SECRET|_PASSWORD|API_KEY)$")


def redact_params(params: dict[str, str]) -> dict[str, str]:
    return {k: ("***" if _SECRET_KEY.search(k) else v) for k, v in params.items()}


CLEANUP_CELL = (
    "import glob as _g, os as _o\n"
    "for _p in _g.glob('/tmp/**/*.zip', recursive=True) + ['/content/gpu_result.zip']:\n"
    "    _o.path.exists(_p) and _o.remove(_p)\n"
    "print('GPU_CLEAN_DONE')\n"
)

RESULT_CELL = (
    "import glob as _g, os as _o, shutil as _s\n"
    "_z = sorted(_g.glob('/tmp/**/*.zip', recursive=True), key=_o.path.getmtime)\n"
    "if _z:\n"
    "    _s.copy(_z[-1], '/content/gpu_result.zip')\n"
    "    print('GPU_RESULT_ZIP_OK', _z[-1], _o.path.getsize('/content/gpu_result.zip'))\n"
    "else:\n"
    "    print('GPU_RESULT_ZIP_MISSING', _g.glob('/tmp/**/*', recursive=True)[:20])\n"
)

SMOKE_SCRIPT = '''import subprocess, zipfile
import torch
gpu = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout.strip()
cuda = torch.cuda.is_available()
name = torch.cuda.get_device_name(0) if cuda else "none"
print(f"GPU_SMOKE {gpu} | cuda: {cuda} | device: {name}", flush=True)
open("/content/gpu_smoke_marker.txt", "w").write(f"gpu={gpu}\\ncuda={cuda}\\ndevice={name}\\n")
with zipfile.ZipFile("/content/gpu_smoke.zip", "w") as z:
    z.write("/content/gpu_smoke_marker.txt")
print("GPU_SMOKE_DONE", flush=True)
'''


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def job_id(kind: str) -> str:
    return f"{kind}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"


def find_colab() -> str | None:
    return shutil.which("colab")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def emit(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        for key in ("status", "job_id", "session", "local_zip", "sha256", "error"):
            if payload.get(key):
                print(f"{key}: {payload[key]}")
        print(json.dumps(payload, indent=2))


# ---------------------------------------------------------------- notebook prep

def _cell_text(cell: dict) -> str:
    src = cell.get("source", "")
    return "".join(src) if isinstance(src, list) else src


def _set_cell_text(cell: dict, text: str) -> None:
    cell["source"] = [line + "\n" for line in text.splitlines()]


def inject_params(nb: dict, params: dict[str, str]) -> int:
    """Replace the LAST `KEY = ...` assignment in code cells. Returns substitutions.

    Last, not first: a later top-level reassignment would otherwise shadow
    the injected value (e.g. a setup cell re-deriving a param).
    """
    done = 0
    for key, value in params.items():
        try:
            ast.literal_eval(value)
        except (ValueError, SyntaxError):
            quoted = len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'"
            if not quoted:
                value = repr(value)  # bare string (shells strip quotes) -> quote it
        pattern = re.compile(rf"^{re.escape(key)}\s*=.*$", re.MULTILINE)
        target = None
        for cell in nb.get("cells", []):
            if cell.get("cell_type") != "code":
                continue
            for m in pattern.finditer(_cell_text(cell)):
                target = (cell, m)
        if target is None:
            raise ValueError(f"param {key!r} not found as assignment in any code cell")
        cell, m = target
        text = _cell_text(cell)
        _set_cell_text(cell, text[: m.start()] + f"{key} = {value}" + text[m.end():])
        done += 1
    return done


def _download_arg(line: str) -> tuple[str, str, str] | None:
    """(indent, arg, comment) for a bare `files.download(...)` line, else None.

    Paren-depth scan (quote-aware): a regex over-captures when a trailing
    comment contains ')'.
    """
    s = line.lstrip()
    indent = line[: len(line) - len(s)]
    if not s.startswith("files.download("):
        return None
    depth, quote, esc = 1, None, False
    for i in range(len("files.download("), len(s)):
        ch = s[i]
        if esc:
            esc = False
            continue
        if quote:
            if ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                rest = s[i + 1:].strip()
                if rest and not rest.startswith("#"):
                    return None
                return indent, s[len("files.download("):i], (f"  {rest}" if rest else "")
    return None


def neutralize(nb: dict) -> int:
    """files.download(...) -> print marker (headless exec has no browser to download to)."""
    count = 0
    for cell in nb.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        lines = _cell_text(cell).splitlines()
        changed = False
        for i, line in enumerate(lines):
            m = _download_arg(line)
            if m:
                indent, arg, comment = m
                lines[i] = f"{indent}print('GPU_FILE', {arg}){comment}"
                changed = True
                count += 1
        if changed:
            _set_cell_text(cell, "\n".join(lines))
    return count


def has_drive_mount(nb: dict) -> bool:
    return any("drive.mount(" in _cell_text(c) for c in nb.get("cells", []) if c.get("cell_type") == "code")


def append_result_cell(nb: dict) -> None:
    nb.setdefault("cells", []).append(
        {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": RESULT_CELL}
    )


def prepend_cleanup_cell(nb: dict) -> None:
    """Delete stale zips so the result cell's 'newest zip' is this run's pack.

    Self-contained (imports its own deps), so always first: it must run before
    any cell that creates a zip, whatever that cell looks like.
    """
    cells = nb.setdefault("cells", [])
    cell = {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": CLEANUP_CELL}
    cells.insert(0, cell)


def inspect_notebook(nb: dict) -> dict:
    params: dict[str, list[str]] = {}
    downloads = 0
    for i, cell in enumerate(nb.get("cells", [])):
        if cell.get("cell_type") != "code":
            continue
        text = _cell_text(cell)
        downloads += text.count("files.download(")
        for name in re.findall(r"^([A-Z_][A-Z0-9_]*)\s*=", text, re.MULTILINE):
            params.setdefault(name, []).append(f"cell {i}")
    return {"cells": len(nb.get("cells", [])), "params": params,
            "drive_mount": has_drive_mount(nb), "files_downloads": downloads}


def build_runner(src: Path, params: dict[str, str], out: Path, allow_drive: bool = False) -> dict:
    nb = json.loads(src.read_text(encoding="utf-8"))
    if has_drive_mount(nb) and not allow_drive:
        raise ValueError(
            f"{src.name} calls drive.mount() which needs interactive OAuth; "
            "use the HF notebook variant or pass --allow-drive"
        )
    if params:
        inject_params(nb, params)
    neutralize(nb)
    prepend_cleanup_cell(nb)
    append_result_cell(nb)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(nb, indent=1), encoding="utf-8")
    return nb


# ---------------------------------------------------------------- colab driving

_ACTIVE_ACCOUNT: str | None = None  # set from --account in main(); None = default keyring login


def _accounts_dir() -> Path:
    return Path(os.environ.get("GPU_ACCOUNTS_DIR", Path.home() / ".config" / "colab-cli" / "accounts"))


def _account_adc_path(name: str) -> Path:
    return _accounts_dir() / f"{name}.json"


def _colab_argv(args: list[str], exe: str) -> list[str]:
    argv = [exe]
    if _ACTIVE_ACCOUNT:
        argv += ["--auth", "adc"]
    return argv + list(args)


def _colab_env() -> dict[str, str]:
    env = dict(os.environ)
    # Colab CLI output (e.g. ultralytics banners with emoji) must be UTF-8:
    # on Windows it otherwise inherits cp1252 and crashes writing it.
    env["PYTHONUTF8"] = "1"
    if _ACTIVE_ACCOUNT:
        env["GOOGLE_APPLICATION_CREDENTIALS"] = str(_account_adc_path(_ACTIVE_ACCOUNT))
    return env


def _check_account_file() -> None:
    if _ACTIVE_ACCOUNT:
        p = _account_adc_path(_ACTIVE_ACCOUNT)
        if not p.is_file():
            raise RuntimeError(
                f"account { _ACTIVE_ACCOUNT!r} ADC file missing: {p}; create once with "
                "`gcloud auth application-default login` for that Google account "
                "(scope colaboratory), then copy the ADC json to this path"
            )


def _run_colab(args: list[str], stream: bool = False, on_line=None) -> tuple[int, list[str]]:
    exe = find_colab()
    if not exe:
        raise RuntimeError("colab CLI not found; install: uv tool install google-colab-cli")
    _check_account_file()
    proc = subprocess.Popen(_colab_argv(args, exe), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", env=_colab_env())
    lines: list[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\n")
        lines.append(line)
        if on_line:
            on_line(line)
        if stream:
            print(line, flush=True)
    rc = proc.wait()
    if stream is False and rc != 0:
        tail = "\n".join(lines[-15:])
        raise RuntimeError(f"colab {' '.join(args[:2])} failed rc={rc}: {tail}")
    return rc, lines


def write_ledger(job: dict) -> Path:
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    path = LEDGER_DIR / f"{job['job_id']}.json"
    path.write_text(json.dumps(job, indent=2), encoding="utf-8")
    return path


class ColabBackend:
    """Backend port (Phase D): the only adapter today.

    A future Kaggle/Modal/MCP adapter implements this same surface
    (provision/exec/upload/download/stop/sessions/usage/log) behind
    BACKENDS[name]; CLI commands must not call `colab` directly.
    Account fallback: --account selects a per-account ADC file
    (GOOGLE_APPLICATION_CREDENTIALS) instead of the shared keyring login,
    so each of the user's free Google accounts has its own quota.
    """

    name = "colab"

    def version_lines(self):
        return _run_colab(["version"])[1]

    def sessions_lines(self):
        return _run_colab(["sessions"])[1]

    def usage_lines(self):
        return _run_colab(["usage"])[1]

    def log_lines(self, session, lines=None, out=None):
        cmd = ["log", "-s", session]
        if lines:
            cmd += ["-n", str(lines)]
        if out:
            cmd += ["-o", out]
        return _run_colab(cmd)[1]

    def provision(self, session: str, gpu: str) -> tuple[str, list[str]]:
        specs = [gpu] + (["L4"] if gpu.upper() == "T4" else [])
        attempts: list[str] = []
        last: RuntimeError | None = None
        for spec in specs:
            try:
                _run_colab(["new", "-s", session, "--gpu", spec])
                attempts.append(f"{spec}: ok")
                return spec, attempts
            except RuntimeError as e:
                attempts.append(f"{spec}: failed")
                last = e
        raise RuntimeError(f"provision failed for {session}: {'; '.join(attempts)}: {last}")

    def exec_file(self, session, path, timeout="0", stream=False, on_line=None):
        return _run_colab(["exec", "-s", session, "-f", str(path), "--timeout", str(timeout)],
                          stream=stream, on_line=on_line)

    def run_script(self, session, gpu, script, keep=True):
        return _run_colab(["run", "-s", session, "--gpu", gpu, "--keep", "--timeout", "0", str(script)], stream=True)

    def upload(self, session, local, remote):
        last: RuntimeError | None = None
        for attempt in (1, 2, 3):
            try:
                return _run_colab(["upload", "-s", session, str(local), remote])
            except RuntimeError as e:  # transient network timeouts happen (finale-full2)
                last = e
                if attempt < 3:
                    time.sleep(2 * attempt)
        raise last

    def download(self, session, remote, dest: Path) -> bool:
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            _run_colab(["download", "-s", session, remote, str(dest)])
            return dest.is_file()
        except RuntimeError:
            return False

    def stop(self, session):
        return _run_colab(["stop", "-s", session])


BACKEND = ColabBackend()
BACKENDS = {"colab": BACKEND}


def download_result(session: str, remote: str, dest: Path) -> bool:
    return BACKEND.download(session, remote, dest)


def sessions_text() -> str:
    return "\n".join(BACKEND.sessions_lines())


def session_exists(name: str, text: str | None = None) -> bool:
    text = sessions_text() if text is None else text
    if "No active sessions" in text:
        return False
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text) is not None


def provision(session: str, gpu: str) -> tuple[str, list[str]]:
    """colab new with spec fallback T4 -> L4. Returns (spec_used, attempts)."""
    return BACKEND.provision(session, gpu)


# ---------------------------------------------------------------- commands

def cmd_doctor(args) -> int:
    exe = find_colab()
    info: dict = {"colab_path": exe, "ok": False, "account": _ACTIVE_ACCOUNT, "backend": BACKEND.name}
    if exe:
        try:
            ver = BACKEND.version_lines()
            info["colab_version"] = ver[-1] if ver else None
            if info["colab_version"] and PINNED_COLAB_VERSION not in info["colab_version"]:
                info["version_warning"] = (
                    f"colab {info['colab_version']} != pinned {PINNED_COLAB_VERSION} "
                    "(proven on Windows); run `gpu.py smoke` before trusting train"
                )
            sess = BACKEND.sessions_lines()
            info["sessions_output"] = sess[-1] if sess else ""
            info["ok"] = True
        except RuntimeError as e:
            info["error"] = str(e)[:500]
            info["hint"] = (
                "ADC account: re-login with scopes openid,userinfo.email,colaboratory and set a "
                "quota project with the Colaboratory API enabled (see docs/GPU_CLI.md Phase D)"
                if _ACTIVE_ACCOUNT else
                "run `colab sessions` once and approve OAuth in browser (one-time)"
            )
    else:
        info["error"] = "colab CLI not installed"
        info["hint"] = "uv tool install google-colab-cli"
    emit(info, args.json)
    return 0 if info["ok"] else 2


def cmd_smoke(args) -> int:
    jid = job_id("smoke")
    job: dict = {"job_id": jid, "kind": "smoke", "status": "running", "created_at": now_iso(),
                 "session": jid, "gpu": args.gpu}
    work = WORK_DIR / jid
    work.mkdir(parents=True, exist_ok=True)
    script = work / "smoke.py"
    script.write_text(SMOKE_SCRIPT, encoding="utf-8")
    dest = ZIP_DIR / f"{jid}.zip"
    job["local_zip"] = str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest)
    write_ledger(job)
    try:
        BACKEND.run_script(jid, args.gpu, script)
        if download_result(jid, "/content/gpu_smoke.zip", dest):
            job["sha256"] = sha256_file(dest)
            job["status"] = "done"
        else:
            job["status"] = "failed"
            job["error"] = "download of /content/gpu_smoke.zip failed"
    except RuntimeError as e:
        job["status"] = "failed"
        job["error"] = str(e)[:1000]
    finally:
        keep = args.keep_session or (job["status"] == "failed" and getattr(args, "keep_on_failure", True))
        if keep:
            job["session_kept"] = True
        else:
            try:
                BACKEND.stop(jid)
            except RuntimeError:
                pass
        write_ledger(job)
    emit({k: job.get(k) for k in ("job_id", "status", "session", "local_zip", "sha256", "error")}, args.json)
    return 0 if job["status"] == "done" else 1


def cmd_train(args) -> int:
    src = Path(args.notebook)
    if not src.is_absolute():
        src = ROOT / src
    if not src.is_file():
        print(f"notebook not found: {src}", file=sys.stderr)
        return 2
    params: dict[str, str] = {}
    for item in args.set or []:
        key, sep, value = item.partition("=")
        if not sep:
            print(f"--set expects KEY=VALUE, got {item!r}", file=sys.stderr)
            return 2
        params[key.strip()] = value.strip()
    jid = args.name or job_id(args.kind)
    if getattr(args, "detach", False):
        child = [sys.executable, str(Path(__file__).resolve()), "train", "--notebook", args.notebook,
                 "--kind", args.kind, "--name", jid, "--gpu", args.gpu, "--json"]
        for item in args.set or []:
            child += ["--set", item]
        if args.init_weights:
            child += ["--init-weights", args.init_weights]
        if args.out:
            child += ["--out", args.out]
        if args.keep_session:
            child += ["--keep-session"]
        if args.allow_drive:
            child += ["--allow-drive"]
        if getattr(args, "reuse_session", False):
            child += ["--reuse-session"]
        if getattr(args, "keep_on_failure", True) is False:
            child += ["--no-keep-on-failure"]
        if getattr(args, "account", None):
            child += ["--account", args.account]
        log_path = WORK_DIR / jid / "train.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        kwargs: dict = {"cwd": str(ROOT), "stdin": subprocess.DEVNULL}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        else:
            kwargs["start_new_session"] = True
        with log_path.open("ab") as logf:
            proc = subprocess.Popen(child, stdout=logf, stderr=subprocess.STDOUT, **kwargs)
        emit({"job_id": jid, "status": "detached", "session": jid, "pid": proc.pid,
              "log": str(log_path.relative_to(ROOT)) if log_path.is_relative_to(ROOT) else str(log_path)}, args.json)
        return 0
    nb_sha = sha256_file(src)
    init_sha = None
    if args.init_weights:
        _ip = Path(args.init_weights)
        _ip = _ip if _ip.is_absolute() else ROOT / _ip
        init_sha = sha256_file(_ip) if _ip.is_file() else None
    fingerprint = hashlib.sha256(json.dumps(
        {"notebook_sha256": nb_sha, "params": params, "init_sha256": init_sha}, sort_keys=True).encode()).hexdigest()
    job: dict = {"job_id": jid, "kind": args.kind, "status": "preparing", "created_at": now_iso(),
                "session": jid, "gpu": args.gpu,
                "notebook": str(src.relative_to(ROOT)) if src.is_relative_to(ROOT) else str(src),
                "notebook_sha256": nb_sha, "fingerprint": fingerprint,
                "params": redact_params(params), "init_weights": args.init_weights}
    runner = WORK_DIR / jid / "runner.ipynb"
    try:
        if args.init_weights and "PREV_WEIGHTS" in params:
            want = Path(params["PREV_WEIGHTS"].strip("\"'")).name
            if want != Path(args.init_weights).name:
                raise ValueError(
                    f"--init-weights basename {Path(args.init_weights).name!r} != "
                    f"PREV_WEIGHTS basename {want!r}; fix one of them before provisioning"
                )
        build_runner(src, params, runner, allow_drive=args.allow_drive)
    except ValueError as e:
        job["status"] = "failed"
        job["error"] = str(e)
        write_ledger(job)
        emit(job, args.json)
        return 2
    dest = Path(args.out) if args.out else ZIP_DIR / f"{jid}.zip"
    if not dest.is_absolute():
        dest = ROOT / dest
    job["local_zip"] = str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest)
    job["status"] = "running"
    write_ledger(job)
    tail: list[str] = []
    _hb_stop = threading.Event()
    _hb_thread: threading.Thread | None = None
    try:
        try:
            usage_lines = BACKEND.usage_lines()
            job["usage_tail"] = usage_lines[-5:]
        except RuntimeError:
            pass  # quota precheck is advisory only
        try:
            exists = session_exists(jid)
        except RuntimeError:
            exists = False
        if exists and not getattr(args, "reuse_session", False):
            raise RuntimeError(f"session {jid} already active; stop it or pass --reuse-session")
        if exists and args.reuse_session:
            job["reused_session"] = True
            job["gpu_used"] = args.gpu
        else:
            used, attempts = provision(jid, args.gpu)
            job["gpu_used"] = used
            job["provision_attempts"] = attempts
        if args.init_weights:
            local = Path(args.init_weights)
            if not local.is_absolute():
                local = ROOT / local
            remote = f"/content/{local.name}"
            BACKEND.upload(jid, local, remote)
            job["init_remote"] = remote
        _hb = {"n": 0, "last": 0.0, "last_line": ""}
        _hb_lock = threading.Lock()

        def _write_progress() -> None:
            job["progress"] = {"lines": _hb["n"], "last_line": _hb["last_line"], "updated_at": now_iso()}
            write_ledger(job)

        def _on_line(line: str) -> None:
            with _hb_lock:
                _hb["n"] += 1
                _hb["last_line"] = line[-200:]
                t = time.time()
                if t - _hb["last"] >= 5:
                    _hb["last"] = t
                    _write_progress()

        def _heartbeat() -> None:
            # Silent stretches (HF downloads: tqdm \r progress never arrives
            # as lines) would otherwise make a healthy job look hung.
            while not _hb_stop.wait(HEARTBEAT_SECONDS):
                with _hb_lock:
                    _write_progress()

        _hb_thread = threading.Thread(target=_heartbeat, daemon=True)
        _hb_thread.start()
        rc, tail = BACKEND.exec_file(jid, runner, timeout="0", stream=True, on_line=_on_line)
        job["exec_rc"] = rc
        got = download_result(jid, REMOTE_RESULT, dest)
        if got and rc == 0:
            job["status"] = "done"
            job["sha256"] = sha256_file(dest)
        else:
            job["status"] = "failed"
            job["error"] = f"exec rc={rc}, result zip downloaded={got}"
            if got:
                job["sha256"] = sha256_file(dest)
    except RuntimeError as e:
        job["status"] = "failed"
        job["error"] = str(e)[:1000]
    finally:
        if _hb_thread is not None:
            _hb_stop.set()
            _hb_thread.join(timeout=2)
        job["stdout_tail"] = tail[-30:]
        keep = args.keep_session or (job["status"] == "failed" and getattr(args, "keep_on_failure", True))
        if keep:
            job["session_kept"] = True
        else:
            try:
                BACKEND.stop(jid)
            except RuntimeError:
                pass
        write_ledger(job)
    emit({k: job.get(k) for k in ("job_id", "status", "session", "local_zip", "sha256", "error", "exec_rc")}, args.json)
    return 0 if job["status"] == "done" else 1


def cmd_inspect(args) -> int:
    src = Path(args.notebook)
    if not src.is_absolute():
        src = ROOT / src
    nb = json.loads(src.read_text(encoding="utf-8"))
    info = inspect_notebook(nb)
    info["notebook"] = str(src.relative_to(ROOT)) if src.is_relative_to(ROOT) else str(src)
    info["notebook_sha256"] = sha256_file(src)
    emit(info, args.json)
    return 0


def cmd_logs(args) -> int:
    lines = BACKEND.log_lines(args.session, args.lines, args.out)
    emit({"session": args.session, "output": "\n".join(lines)}, args.json)
    return 0


def cmd_usage(args) -> int:
    lines = BACKEND.usage_lines()
    emit({"output": "\n".join(lines)}, args.json)
    return 0


CHECKPOINT_SCRIPT = '''import glob, os, zipfile
cands = sorted(set(glob.glob("/content/**/last.pt", recursive=True) + glob.glob("/tmp/**/last.pt", recursive=True) + glob.glob("/content/**/results.csv", recursive=True)), key=os.path.getmtime)
with zipfile.ZipFile("/content/gpu_checkpoint.zip", "w") as z:
    for c in cands[-10:]:
        z.write(c, os.path.relpath(c, "/"))
print("GPU_CHECKPOINT_OK", len(cands))
'''


def cmd_checkpoint(args) -> int:
    work = WORK_DIR / args.session
    work.mkdir(parents=True, exist_ok=True)
    script = work / "checkpoint.py"
    script.write_text(CHECKPOINT_SCRIPT, encoding="utf-8")
    dest = Path(args.out) if args.out else ZIP_DIR / f"{args.session}-checkpoint.zip"
    if not dest.is_absolute():
        dest = ROOT / dest
    BACKEND.exec_file(args.session, script, timeout="300")
    got = download_result(args.session, "/content/gpu_checkpoint.zip", dest)
    emit({"session": args.session, "status": "done" if got else "failed",
          "local_zip": str(dest), "sha256": sha256_file(dest) if got else None}, args.json)
    return 0 if got else 1


def cmd_promote(args) -> int:
    """Phase E: stage + diff only. NEVER touches models/registry/."""
    path = LEDGER_DIR / f"{args.job_id}.json"
    if not path.is_file():
        emit({"error": f"no ledger for {args.job_id}"}, args.json)
        return 2
    job = json.loads(path.read_text(encoding="utf-8"))
    dest = Path(job.get("local_zip") or "")
    if not dest.is_absolute():
        dest = ROOT / dest
    if not dest.is_file() and (ZIP_DIR / f"{args.job_id}.zip").is_file():
        dest = ZIP_DIR / f"{args.job_id}.zip"
    payload: dict = {"job_id": args.job_id, "registry_touched": False, "anchor": args.anchor,
                     "keep_below": args.keep_below, "gates": "not_run"}
    if job.get("status") != "done" or not dest.is_file():
        payload.update({"status": "failed", "gates": "skipped",
                        "error": f"job status={job.get('status')}, zip exists={dest.is_file()}"})
        emit(payload, args.json)
        return 1
    payload["sha_ok"] = (sha256_file(dest) == job["sha256"]) if job.get("sha256") else None
    staging = WORK_DIR / args.job_id / "staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest) as zf:
        for member in zf.infolist():
            target = (staging / member.filename).resolve()
            if not target.is_relative_to(staging.resolve()):
                continue
            zf.extract(member, staging)
    payload["staging"] = str(staging.relative_to(ROOT)) if staging.is_relative_to(ROOT) else str(staging)
    report_text = ""
    for rp in sorted(staging.rglob("*report*.txt")):
        report_text += rp.read_text(encoding="utf-8", errors="ignore") + "\n"
    m = re.search(r"(?:mAP50|overall)[^0-9]{0,24}([0-9]*\.?[0-9]+)", report_text)
    map50 = float(m.group(1)) if m and 0 <= float(m.group(1)) <= 1 else None
    payload["map50"] = map50
    payload["delta_vs_anchor"] = round(map50 - args.anchor, 4) if map50 is not None else None
    if map50 is None:
        payload["verdict"] = "UNKNOWN"
    elif map50 < args.keep_below:
        payload["verdict"] = "KEEP_CURRENT"
    else:
        payload["verdict"] = "PROMOTE_CANDIDATE"
    if args.run_gates:
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"],
                              cwd=str(ROOT), capture_output=True, text=True)
        tail = (proc.stdout or "").strip().splitlines()[-5:]
        payload["gates"] = {"rc": proc.returncode, "tail": tail}
    payload["status"] = "staged"
    emit(payload, args.json)
    return 1 if payload.get("sha_ok") is False else 0


def cmd_status(args) -> int:
    if args.job_id:
        path = LEDGER_DIR / f"{args.job_id}.json"
        if not path.is_file():
            emit({"error": f"no ledger for {args.job_id}"}, args.json)
            return 2
        emit(json.loads(path.read_text(encoding="utf-8")), args.json)
        return 0
    jobs = []
    if LEDGER_DIR.is_dir():
        for p in sorted(LEDGER_DIR.glob("*.json")):
            try:
                jobs.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
    payload: dict = {"jobs": [{k: j.get(k) for k in ("job_id", "kind", "status", "created_at", "progress")} for j in jobs]}
    if find_colab():
        try:
            sess = BACKEND.sessions_lines()
            payload["colab_sessions"] = sess[-1] if sess else ""
        except RuntimeError as e:
            payload["colab_sessions_error"] = str(e)[:300]
    emit(payload, args.json)
    return 0


def cmd_stop(args) -> int:
    BACKEND.stop(args.session)
    path = LEDGER_DIR / f"{args.session}.json"
    if path.is_file():
        job = json.loads(path.read_text(encoding="utf-8"))
        job["status"] = "stopped"
        write_ledger(job)
    emit({"session": args.session, "status": "stopped"}, args.json)
    return 0


def main(argv: list[str] | None = None) -> int:
    for _stream in (sys.stdout, sys.stderr):  # streamed notebook output may carry emoji
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--json", action="store_true")
        sp.add_argument("--account", default=None,
                        help="free-account profile (ADC file ~/.config/colab-cli/accounts/<name>.json); default = shared keyring login")
        return sp

    common(sub.add_parser("doctor", help="check colab CLI + auth"))
    sp = common(sub.add_parser("smoke", help="provision T4, run GPU check, fetch proof zip, teardown"))
    sp.add_argument("--gpu", default="T4")
    sp.add_argument("--keep-session", action="store_true")
    sp.add_argument("--keep-on-failure", action=argparse.BooleanOptionalAction, default=True,
                    help="keep session when the job fails, for salvage (default on); --no-keep-on-failure stops anyway")

    sp = common(sub.add_parser("train", help="run a training notebook headlessly on Colab GPU"))
    sp.add_argument("--notebook", required=True, help="path to .ipynb (HF variants recommended)")
    sp.add_argument("--kind", default="train")
    sp.add_argument("--name", default=None, help="job id (default: <kind>-<timestamp>)")
    sp.add_argument("--gpu", default="T4")
    sp.add_argument("--set", action="append", metavar="KEY=VALUE", help="params-cell assignment override (repeatable)")
    sp.add_argument("--init-weights", default=None, help="local .pt uploaded to /content/ before exec")
    sp.add_argument("--out", default=None, help="destination zip (default notebooks/training_output_zips/<job>.zip)")
    sp.add_argument("--keep-session", action="store_true")
    sp.add_argument("--keep-on-failure", action=argparse.BooleanOptionalAction, default=True,
                    help="keep session when the job fails, for salvage (default on); --no-keep-on-failure stops anyway")
    sp.add_argument("--allow-drive", action="store_true", help="allow notebooks that call drive.mount()")
    sp.add_argument("--detach", action="store_true", help="spawn detached child; poll with `status` (log in .gpu_jobs/<job>/train.log)")
    sp.add_argument("--reuse-session", action="store_true", help="reuse existing session of same name instead of provisioning")

    sp = common(sub.add_parser("inspect", help="list notebook params/drive/download facts"))
    sp.add_argument("notebook")

    sp = common(sub.add_parser("logs", help="colab log for a session"))
    sp.add_argument("--session", required=True)
    sp.add_argument("-n", "--lines", type=int, default=None)
    sp.add_argument("-o", "--out", default=None)

    common(sub.add_parser("usage", help="colab compute-unit usage"))

    sp = common(sub.add_parser("checkpoint", help="zip newest last.pt/results.csv from a kept session and download"))
    sp.add_argument("--session", required=True)
    sp.add_argument("--out", default=None)

    sp = common(sub.add_parser("promote", help="stage a done job's zip + verdict diff (never touches registry)"))
    sp.add_argument("job_id")
    sp.add_argument("--anchor", type=float, default=0.8293)
    sp.add_argument("--keep-below", type=float, default=0.8193)
    sp.add_argument("--run-gates", action="store_true", help="also run full pytest verify")

    sp = common(sub.add_parser("status", help="list jobs or show one ledger entry"))
    sp.add_argument("job_id", nargs="?", default=None)

    sp = common(sub.add_parser("stop", help="stop a colab session"))
    sp.add_argument("--session", required=True)

    args = p.parse_args(argv)
    global _ACTIVE_ACCOUNT
    _ACTIVE_ACCOUNT = getattr(args, "account", None)
    handler = {"doctor": cmd_doctor, "smoke": cmd_smoke, "train": cmd_train,
               "status": cmd_status, "stop": cmd_stop, "inspect": cmd_inspect,
               "logs": cmd_logs, "usage": cmd_usage, "checkpoint": cmd_checkpoint,
               "promote": cmd_promote}[args.cmd]
    try:
        return handler(args)
    except RuntimeError as e:
        emit({"status": "error", "error": str(e)[:1000]}, getattr(args, "json", False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

