"""Internal GPU CLI (scripts/gpu.py): notebook prep + fake-colab train flow.

The fake ``_run_colab`` records every argv it is called with and mimics the
real ``colab`` CLI's line output, so tests assert on the actual commands the
CLI would run (provision/exec/download/stop, session, GPU spec) instead of
only on return codes.
"""

import hashlib
import importlib.util
import json
import re
import types
from pathlib import Path

GPU_PY = Path(__file__).resolve().parents[2] / "scripts" / "gpu.py"
spec = importlib.util.spec_from_file_location("gpu_cli", GPU_PY)
gpu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu)


def _nb(cells):
    return {"cells": [{"cell_type": "code", "source": c} for c in cells]}


def _texts(nb):
    out = []
    for c in nb["cells"]:
        src = c.get("source", "")
        out.append("".join(src) if isinstance(src, list) else src)
    return out


def test_inject_params_replaces_assignment():
    nb = _nb(["EPOCHS = 20\nPREV_WEIGHTS = None\nprint(EPOCHS)"])
    assert gpu.inject_params(nb, {"EPOCHS": "12"}) == 1
    text = "".join(nb["cells"][0]["source"])
    assert "EPOCHS = 12" in text
    assert "PREV_WEIGHTS = None" in text


def test_inject_params_unknown_key_raises():
    nb = _nb(["EPOCHS = 5"])
    try:
        gpu.inject_params(nb, {"NOPE": "1"})
    except ValueError as e:
        assert "NOPE" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_inject_params_bare_string_value_gets_quoted():
    # PowerShell strips embedded quotes passing args to native exes, so
    # --set PREV_WEIGHTS="/content/best_f007.pt" arrives bare; --set
    # FOLDER=images_000 is bare by design in the docs examples. Both must
    # inject as valid Python string literals, not bare names/paths.
    nb = _nb(['PREV_WEIGHTS = "/content/old.pt"\nFOLDER = "images_000"\nprint(FOLDER)'])
    assert (
        gpu.inject_params(nb, {"PREV_WEIGHTS": "/content/best_f007.pt", "FOLDER": "images_001"})
        == 2
    )
    text = "".join(nb["cells"][0]["source"])
    assert "PREV_WEIGHTS = '/content/best_f007.pt'" in text
    assert "FOLDER = 'images_001'" in text
    compile(text, "<cell>", "exec")  # must be syntactically valid

    # Properly quoted values stay raw (double quotes preserved).
    nb2 = _nb(["PREV_WEIGHTS = None\n"])
    gpu.inject_params(nb2, {"PREV_WEIGHTS": '"/content/best.pt"'})
    assert 'PREV_WEIGHTS = "/content/best.pt"' in "".join(nb2["cells"][0]["source"])


def test_inject_params_replaces_last_assignment():
    nb = _nb(["EPOCHS = 20\n", "EPOCHS = 5\nprint(EPOCHS)\n"])
    assert gpu.inject_params(nb, {"EPOCHS": "12"}) == 1
    assert "EPOCHS = 20" in "".join(nb["cells"][0]["source"])
    assert "EPOCHS = 12" in "".join(nb["cells"][1]["source"])


def test_inject_params_backslash_value_is_literal():
    nb = _nb(["PREV_WEIGHTS = None\n"])
    value = r'"C:\Users\test\best.pt"'
    assert gpu.inject_params(nb, {"PREV_WEIGHTS": value}) == 1
    assert f"PREV_WEIGHTS = {value}" in "".join(nb["cells"][0]["source"])


def test_neutralize_files_download():
    nb = _nb(["from google.colab import files\nfiles.download(zip_path)\nprint('done')"])
    assert gpu.neutralize(nb) == 1
    text = "".join(nb["cells"][0]["source"])
    assert "files.download" not in text
    assert "print('GPU_FILE', zip_path)" in text


def test_neutralize_trailing_comment_and_multiple():
    nb = _nb(
        [
            "files.download(zip_path)  # the artifact\n"
            "files.download(os.path.join(ROOT, 'metadata.json'))\n"
        ]
    )
    assert gpu.neutralize(nb) == 2
    text = "".join(nb["cells"][0]["source"])
    assert "files.download" not in text
    assert "print('GPU_FILE', zip_path)  # the artifact" in text
    assert "print('GPU_FILE', os.path.join(ROOT, 'metadata.json'))" in text


def test_neutralize_paren_in_comment_and_string_arg():
    nb = _nb(
        [
            "files.download(zip_path)  # pack (final)\n"
            "files.download(os.path.join(ROOT, 'a(b).zip'))\n"
        ]
    )
    assert gpu.neutralize(nb) == 2
    text = "".join(nb["cells"][0]["source"])
    assert "print('GPU_FILE', zip_path)  # pack (final)" in text
    assert "print('GPU_FILE', os.path.join(ROOT, 'a(b).zip'))" in text
    compile(text, "<cell>", "exec")


def test_build_runner_appends_result_cell_and_guards_drive(tmp_path):
    src = tmp_path / "nb.ipynb"
    src.write_text(json.dumps(_nb(["EPOCHS = 5\nfiles.download(zip_path)"])), encoding="utf-8")
    out = tmp_path / "runner.ipynb"
    gpu.build_runner(src, {"EPOCHS": "2"}, out)
    runner = json.loads(out.read_text(encoding="utf-8"))
    all_text = "\n".join(_texts(runner))
    assert "EPOCHS = 2" in all_text
    assert "GPU_CLEAN_DONE" in all_text
    assert "GPU_RESULT_ZIP_OK" in "".join(runner["cells"][-1]["source"])

    drive_src = tmp_path / "drive.ipynb"
    drive_src.write_text(
        json.dumps(_nb(["from google.colab import drive\ndrive.mount('/content/drive')"])),
        encoding="utf-8",
    )
    try:
        gpu.build_runner(drive_src, {}, tmp_path / "r2.ipynb")
    except ValueError as e:
        assert "drive.mount" in str(e)
    else:
        raise AssertionError("expected drive guard")


def test_cleanup_cell_is_first_and_before_zip_creation(tmp_path):
    # Params-first shape (train_bmd_loop.ipynb): zip created in a later cell.
    src = tmp_path / "loop_like.ipynb"
    src.write_text(
        json.dumps(
            _nb(
                [
                    "EPOCHS = 20\nROOT = '/tmp/bmd_loop'\n",
                    "zip_path = __import__('shutil').make_archive('/tmp/bmd_loop/pack', 'zip', root_dir=ROOT, base_dir='pack')\n"
                    "from google.colab import files\nfiles.download(zip_path)\n",
                ]
            )
        ),
        encoding="utf-8",
    )
    out = tmp_path / "runner1.ipynb"
    gpu.build_runner(src, {}, out)
    texts = _texts(json.loads(out.read_text(encoding="utf-8")))
    clean_idx = next(i for i, t in enumerate(texts) if "GPU_CLEAN_DONE" in t)
    zip_idx = next(i for i, t in enumerate(texts) if "make_archive" in t)
    assert clean_idx == 0 and clean_idx < zip_idx

    # Zip-creation-in-first-cell shape (.gpu_jobs/mini_detach.ipynb, the
    # detachtest001 failure): cleanup must still come first.
    src2 = tmp_path / "mini_like.ipynb"
    src2.write_text(
        json.dumps(
            _nb(
                [
                    "import zipfile\n"
                    "with zipfile.ZipFile('/tmp/mini_pack.zip', 'w') as z:\n    z.writestr('m.txt', 'x')\n"
                    "from google.colab import files\nfiles.download('/tmp/mini_pack.zip')\n",
                ]
            )
        ),
        encoding="utf-8",
    )
    out2 = tmp_path / "runner2.ipynb"
    gpu.build_runner(src2, {}, out2)
    texts2 = _texts(json.loads(out2.read_text(encoding="utf-8")))
    clean_idx2 = next(i for i, t in enumerate(texts2) if "GPU_CLEAN_DONE" in t)
    zip_idx2 = next(i for i, t in enumerate(texts2) if "ZipFile(" in t)
    assert clean_idx2 == 0 and clean_idx2 < zip_idx2


def test_job_id_and_find_colab(monkeypatch):
    assert re.fullmatch(r"train-\d{8}-\d{6}-[0-9a-f]{6}", gpu.job_id("train"))
    monkeypatch.setattr(
        gpu.shutil, "which", lambda exe: "C:/fake/colab.exe" if exe == "colab" else None
    )
    assert gpu.find_colab() == "C:/fake/colab.exe"
    monkeypatch.setattr(gpu.shutil, "which", lambda exe: None)
    assert gpu.find_colab() is None


def test_redact_and_inspect():
    assert gpu.redact_params({"HF_TOKEN": "x", "EPOCHS": "5"}) == {"HF_TOKEN": "***", "EPOCHS": "5"}
    info = gpu.inspect_notebook(_nb(["EPOCHS = 5\nfiles.download(p)\n"]))
    assert info["drive_mount"] is False
    assert info["files_downloads"] == 1
    assert "EPOCHS" in info["params"]


def _fake_run_factory(exec_rc=0, calls=None, download_writes=True, sessions_lines=None):
    calls = calls if calls is not None else []

    def fake(args, stream=False, on_line=None):
        calls.append(list(args))
        if args[0] == "usage":
            return 0, ["usage ok"]
        if args[0] == "version":
            return 0, ["Version: 0.8.1"]
        if args[0] == "log":
            return 0, ["log line 1", "log line 2"]
        if args[0] == "sessions":
            return 0, (
                sessions_lines
                if sessions_lines is not None
                else ["[colab] No active sessions found on server."]
            )
        if args[0] == "exec":
            if on_line:
                on_line("epoch 1/2 done")
            return exec_rc, ["GPU_RESULT_ZIP_OK"]
        if args[0] == "download":
            if download_writes:
                Path(args[-1]).write_bytes(b"fake-zip")
                return 0, ["downloaded"]
            return 0, ["download produced no file"]
        return 0, ["ok"]

    return fake


def _train_args(nb_path, **kw):
    base = dict(
        notebook=str(nb_path),
        kind="train",
        name="fakejob1",
        gpu="T4",
        set=["EPOCHS=5"],
        init_weights=None,
        out=None,
        keep_session=False,
        keep_on_failure=True,
        allow_drive=False,
        detach=False,
        reuse_session=False,
        json=True,
    )
    base.update(kw)
    return types.SimpleNamespace(**base)


def _setup_dirs(monkeypatch, tmp_path):
    monkeypatch.setattr(gpu, "WORK_DIR", tmp_path / "work")
    monkeypatch.setattr(gpu, "LEDGER_DIR", tmp_path / "ledgers")
    monkeypatch.setattr(gpu, "ZIP_DIR", tmp_path / "zips")
    nb = tmp_path / "nb.ipynb"
    nb.write_text(json.dumps(_nb(["EPOCHS = 20\nprint(EPOCHS)"])), encoding="utf-8")
    return nb


def _verbs(calls):
    return [c[0] for c in calls]


def test_train_fake_success(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls))
    assert gpu.cmd_train(_train_args(nb)) == 0
    assert _verbs(calls) == ["usage", "sessions", "new", "exec", "download", "stop"]
    assert ["new", "-s", "fakejob1", "--gpu", "T4"] in calls
    exec_call = next(c for c in calls if c[0] == "exec")
    assert exec_call[1:4] == ["-s", "fakejob1", "-f"]
    assert exec_call[4].endswith(str(Path("fakejob1") / "runner.ipynb"))
    assert exec_call[5:] == ["--timeout", "0"]
    dest = gpu.ZIP_DIR / "fakejob1.zip"
    assert ["download", "-s", "fakejob1", "/content/gpu_result.zip", str(dest)] in calls
    assert ["stop", "-s", "fakejob1"] in calls

    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "done"
    assert ledger["gpu_used"] == "T4"
    assert ledger["progress"]["lines"] == 1
    assert ledger["notebook_sha256"]
    assert ledger["fingerprint"]
    assert ledger["sha256"] == hashlib.sha256(b"fake-zip").hexdigest()
    assert not ledger.get("session_kept")


def test_train_fake_exec_failure(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(1, calls))
    assert gpu.cmd_train(_train_args(nb)) == 1
    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "failed"
    assert ledger["exec_rc"] == 1
    # Failure keeps the session by default, for salvage (was: always stopped)
    assert "stop" not in _verbs(calls)
    assert ledger["session_kept"] is True


def test_train_missing_result_zip_fails(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls, download_writes=False))
    assert gpu.cmd_train(_train_args(nb)) == 1
    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "failed"
    assert ledger["exec_rc"] == 0
    assert "downloaded=False" in ledger["error"]
    assert not ledger.get("sha256")
    assert "stop" not in _verbs(calls)
    assert ledger["session_kept"] is True


def test_train_failure_no_keep_on_failure_stops(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(1, calls))
    assert gpu.cmd_train(_train_args(nb, keep_on_failure=False)) == 1
    assert "stop" in _verbs(calls)
    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "failed"
    assert not ledger.get("session_kept")


def test_train_keep_session_skips_stop(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls))
    assert gpu.cmd_train(_train_args(nb, keep_session=True)) == 0
    assert _verbs(calls) == ["usage", "sessions", "new", "exec", "download"]


def test_train_reuse_session_skips_provision(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(
        gpu, "_run_colab", _fake_run_factory(0, calls, sessions_lines=["[colab] fakejob1 (T4)"])
    )
    assert gpu.cmd_train(_train_args(nb, reuse_session=True)) == 0
    assert "new" not in _verbs(calls)
    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "done"
    assert ledger["reused_session"] is True
    naive_gpu = ledger["gpu_used"]
    assert naive_gpu == "T4"


def test_train_init_weights_mismatch_fails_before_provision(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls))
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"x")
    args = _train_args(nb, set=['PREV_WEIGHTS="/content/other.pt"'], init_weights=str(weights))
    assert gpu.cmd_train(args) == 2
    assert calls == []
    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "failed"
    assert "basename" in ledger["error"]


def test_provision_fallback_t4_to_l4(monkeypatch):
    calls = []

    def fake_run(args, stream=False, on_line=None):
        calls.append(list(args))
        if args[0] == "new" and args[args.index("--gpu") + 1] == "T4":
            raise RuntimeError("no T4 capacity")
        return 0, ["ok"]

    monkeypatch.setattr(gpu, "_run_colab", fake_run)
    used, attempts = gpu.provision("sess1", "T4")
    assert used == "L4"
    assert attempts == ["T4: failed", "L4: ok"]
    assert [c[c.index("--gpu") + 1] for c in calls] == ["T4", "L4"]


def test_run_colab_argv_and_rc_semantics(monkeypatch):
    monkeypatch.setattr(gpu, "find_colab", lambda: "colab.exe")
    monkeypatch.setattr(gpu, "_ACTIVE_ACCOUNT", None)
    state = {"rc": 0, "lines": [], "argv": None}

    class FakeProc:
        def __init__(self):
            self.stdout = iter([f"{line}\n" for line in state["lines"]])

        def wait(self):
            return state["rc"]

    def fake_popen(argv, **kw):
        state["argv"] = list(argv)
        state["kw"] = kw
        return FakeProc()

    monkeypatch.setattr(gpu.subprocess, "Popen", fake_popen)

    state.update(rc=0, lines=["ok line"])
    rc, out = gpu._run_colab(["sessions"])
    assert (rc, out) == (0, ["ok line"])
    assert state["argv"] == ["colab.exe", "sessions"]
    # UTF-8 forced on the child: ultralytics banners carry emoji that crash
    # a cp1252-stdout colab CLI on Windows (tinyreal001, 2026-12-14).
    assert state["kw"]["encoding"] == "utf-8"
    assert state["kw"]["errors"] == "replace"
    assert state["kw"]["env"]["PYTHONUTF8"] == "1"

    state.update(rc=3, lines=["boom"])
    try:
        gpu._run_colab(["sessions"])
    except RuntimeError as e:
        assert "failed rc=3" in str(e) and "boom" in str(e)
    else:
        raise AssertionError("expected RuntimeError on rc!=0 (non-stream)")

    seen = []
    rc, out = gpu._run_colab(["exec", "-s", "s1"], stream=True, on_line=seen.append)
    assert (rc, out) == (3, ["boom"])
    assert seen == ["boom"]


def test_account_argv_and_missing_adc(monkeypatch, tmp_path):
    monkeypatch.setenv("GPU_ACCOUNTS_DIR", str(tmp_path / "accounts"))
    monkeypatch.setattr(gpu, "_ACTIVE_ACCOUNT", "alt2")
    assert gpu._colab_argv(["sessions"], "colab.exe") == ["colab.exe", "--auth", "adc", "sessions"]
    env = gpu._colab_env()
    assert env["GOOGLE_APPLICATION_CREDENTIALS"].endswith("alt2.json")
    try:
        gpu._check_account_file()
    except RuntimeError as e:
        assert "ADC file missing" in str(e)
    else:
        raise AssertionError("expected missing ADC error")
    # default (no account) unchanged
    monkeypatch.setattr(gpu, "_ACTIVE_ACCOUNT", None)
    assert gpu._colab_argv(["sessions"], "colab.exe") == ["colab.exe", "sessions"]


def test_promote_stages_and_never_touches_registry(monkeypatch, tmp_path, capsys):
    import hashlib
    import zipfile as zf

    monkeypatch.setattr(gpu, "WORK_DIR", tmp_path / "work")
    monkeypatch.setattr(gpu, "LEDGER_DIR", tmp_path / "ledgers")
    monkeypatch.setattr(gpu, "ZIP_DIR", tmp_path / "zips")
    gpu.LEDGER_DIR.mkdir(parents=True)
    gpu.ZIP_DIR.mkdir(parents=True)
    pack = tmp_path / "pack.zip"
    with zf.ZipFile(pack, "w") as z:
        z.writestr(
            "finale_report.txt",
            "finale mAP50 (full val): 0.8500\ndelta vs loop-8 anchor (0.8293): +0.0207\n",
        )
        z.writestr("best.pt", "weights")
    sha = hashlib.sha256(pack.read_bytes()).hexdigest()
    (gpu.LEDGER_DIR / "jobx.json").write_text(
        json.dumps({"job_id": "jobx", "status": "done", "local_zip": str(pack), "sha256": sha}),
        encoding="utf-8",
    )
    registry_meta = gpu.ROOT / "models" / "registry" / "india-yolov8n-final" / "metadata.json"
    before = (
        hashlib.sha256(registry_meta.read_bytes()).hexdigest() if registry_meta.is_file() else None
    )
    args = types.SimpleNamespace(
        job_id="jobx", anchor=0.8293, keep_below=0.8193, run_gates=False, json=True
    )
    assert gpu.cmd_promote(args) == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["verdict"] == "PROMOTE_CANDIDATE"
    assert payload["map50"] == 0.85
    assert payload["sha_ok"] is True
    assert payload["registry_touched"] is False
    staging = gpu.WORK_DIR / "jobx" / "staging"
    assert (staging / "finale_report.txt").is_file()
    if before:
        assert hashlib.sha256(registry_meta.read_bytes()).hexdigest() == before


def test_train_detach_spawns_child_without_detach_flag(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    seen = {}

    class FakeProc:
        pid = 4242

    def fake_popen(argv, **kw):
        seen["argv"] = argv
        return FakeProc()

    monkeypatch.setattr(gpu.subprocess, "Popen", fake_popen)
    args = _train_args(nb, name="detachjob1", detach=True)
    assert gpu.cmd_train(args) == 0
    assert "detachjob1" in seen["argv"]
    assert "--detach" not in seen["argv"]
    assert seen["argv"][0] == gpu.sys.executable
    assert "train" in seen["argv"] and "--json" in seen["argv"]
    assert "--no-keep-on-failure" not in seen["argv"]

    seen.clear()
    args2 = _train_args(nb, name="detachjob2", detach=True, keep_on_failure=False)
    assert gpu.cmd_train(args2) == 0
    assert "--no-keep-on-failure" in seen["argv"]


def test_upload_retries_transient_failures(monkeypatch, tmp_path):
    slept = []
    monkeypatch.setattr(gpu.time, "sleep", lambda s: slept.append(s))
    calls = []

    def flaky(args, stream=False, on_line=None):
        calls.append(list(args))
        if len(calls) < 3:
            raise RuntimeError("upload timed out")
        return 0, ["uploaded"]

    monkeypatch.setattr(gpu, "_run_colab", flaky)
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"x")
    rc, _ = gpu.BACKEND.upload("sess1", weights, "/content/best.pt")
    assert rc == 0
    assert calls == [["upload", "-s", "sess1", str(weights), "/content/best.pt"]] * 3
    assert slept == [2, 4]

    def always_fail(args, stream=False, on_line=None):
        raise RuntimeError("upload down")

    monkeypatch.setattr(gpu, "_run_colab", always_fail)
    try:
        gpu.BACKEND.upload("sess1", weights, "/content/best.pt")
    except RuntimeError as e:
        assert "upload down" in str(e)
    else:
        raise AssertionError("expected RuntimeError after retries")


def test_smoke_success_stops_failure_keeps(monkeypatch, tmp_path):
    _setup_dirs(monkeypatch, tmp_path)
    args = types.SimpleNamespace(gpu="T4", keep_session=False, json=True)

    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls))
    assert gpu.cmd_smoke(args) == 0
    assert "run" in _verbs(calls) and "stop" in _verbs(calls)

    calls2 = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls2, download_writes=False))
    assert gpu.cmd_smoke(args) == 1
    assert "stop" not in _verbs(calls2)
    ledgers = [json.loads(p.read_text(encoding="utf-8")) for p in gpu.LEDGER_DIR.glob("*.json")]
    failed = [j for j in ledgers if j["status"] == "failed"]
    assert failed and failed[0]["session_kept"] is True


def test_status_and_stop_commands(monkeypatch, tmp_path, capsys):
    _setup_dirs(monkeypatch, tmp_path)
    monkeypatch.setattr(gpu, "find_colab", lambda: "colab.exe")  # absent in CI
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls))
    gpu.write_ledger(
        {
            "job_id": "fakejob1",
            "kind": "train",
            "status": "running",
            "created_at": "t",
            "progress": {"lines": 3},
        }
    )

    assert gpu.cmd_status(types.SimpleNamespace(job_id=None, json=True)) == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["jobs"][0]["job_id"] == "fakejob1"
    assert payload["jobs"][0]["progress"] == {"lines": 3}
    assert payload["colab_sessions"] == "[colab] No active sessions found on server."

    assert gpu.cmd_status(types.SimpleNamespace(job_id="fakejob1", json=True)) == 0
    assert json.loads(capsys.readouterr().out.strip())["status"] == "running"

    assert gpu.cmd_stop(types.SimpleNamespace(session="fakejob1", json=True)) == 0
    assert ["stop", "-s", "fakejob1"] in calls
    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "stopped"


def test_checkpoint_command_downloads_zip(monkeypatch, tmp_path, capsys):
    _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls))
    args = types.SimpleNamespace(session="sess9", out=None, json=True)
    assert gpu.cmd_checkpoint(args) == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["status"] == "done"
    assert payload["local_zip"].endswith("sess9-checkpoint.zip")
    assert payload["sha256"] == hashlib.sha256(b"fake-zip").hexdigest()
    assert _verbs(calls) == ["exec", "download"]


def test_session_exists_token_match():
    assert gpu.session_exists("job1", "[colab] job1 (T4)")
    assert gpu.session_exists("job1", "[colab] 'job1' running")
    assert not gpu.session_exists("job1", "[colab] job10 running")
    assert not gpu.session_exists("job1", "[colab] No active sessions found on server.")


def test_logs_and_usage_passthrough(monkeypatch, tmp_path, capsys):
    _setup_dirs(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(gpu, "_run_colab", _fake_run_factory(0, calls))

    assert gpu.cmd_usage(types.SimpleNamespace(json=True)) == 0
    assert json.loads(capsys.readouterr().out.strip())["output"] == "usage ok"
    assert ["usage"] in calls

    args = types.SimpleNamespace(session="sess9", lines=5, out=None, json=True)
    assert gpu.cmd_logs(args) == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["output"] == "log line 1\nlog line 2"
    assert ["log", "-s", "sess9", "-n", "5"] in calls


def test_train_heartbeat_writes_progress_during_silence(monkeypatch, tmp_path):
    nb = _setup_dirs(monkeypatch, tmp_path)
    monkeypatch.setattr(gpu, "HEARTBEAT_SECONDS", 0.05)

    def fake(args, stream=False, on_line=None):
        if args[0] == "sessions":
            return 0, ["[colab] No active sessions found on server."]
        if args[0] == "exec":
            gpu.time.sleep(0.35)  # silence: no lines arrive
            return 0, ["done"]
        if args[0] == "download":
            Path(args[-1]).write_bytes(b"fake-zip")
            return 0, ["downloaded"]
        return 0, ["ok"]

    monkeypatch.setattr(gpu, "_run_colab", fake)
    assert gpu.cmd_train(_train_args(nb)) == 0
    ledger = json.loads((gpu.LEDGER_DIR / "fakejob1.json").read_text(encoding="utf-8"))
    assert ledger["status"] == "done"
    assert ledger["progress"]["lines"] == 0
    assert ledger["progress"]["updated_at"] > ledger["created_at"]


def test_inspect_command(monkeypatch, tmp_path, capsys):
    nb = _setup_dirs(monkeypatch, tmp_path)
    args = types.SimpleNamespace(notebook=str(nb), json=True)
    assert gpu.cmd_inspect(args) == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert "EPOCHS" in payload["params"]
    assert payload["drive_mount"] is False
    assert len(payload["notebook_sha256"]) == 64
