"""Bounded operator lease: candidate-only activation, hours, budget, revoke."""

from datetime import datetime

from adaptive_traffic.core import authority as authority_module
from adaptive_traffic.core.authority import (
    AuthorityLease,
    AuthorityRegistry,
    load_lease,
    verify_cosign_bundle,
)

_NOW = datetime(2026, 12, 8, 11, 0)


def _lease(**overrides):
    base = dict(
        intersection_id="loop-1",
        operator="traffic-engineer",
        shadow_verdict="DEPLOY_CANDIDATE",
        max_writes=2,
        valid_hours=(10, 12),
    )
    base.update(overrides)
    return AuthorityLease(**base)


def test_activation_requires_shadow_candidate():
    reg = AuthorityRegistry()
    assert reg.activate(_lease(shadow_verdict="HOLD"), _NOW) == "shadow_not_deploy_candidate"
    assert reg.activate(_lease(), _NOW) == "ok"
    assert reg.leases["loop-1"].operator == "traffic-engineer"


def test_activation_requires_write_budget():
    assert AuthorityRegistry().activate(_lease(max_writes=0), _NOW) == "no_write_budget"


def test_authorization_respects_approved_hours():
    reg = AuthorityRegistry()
    reg.activate(_lease(), _NOW)
    assert reg.authorize("loop-1", datetime(2026, 12, 8, 9, 0)) == (False, "outside_approved_hours")
    assert reg.authorize("loop-1", _NOW) == (True, "leased")
    assert reg.authorize("unknown", _NOW) == (False, "no_lease")


def test_budget_exhaustion_revokes_lease():
    reg = AuthorityRegistry()
    reg.activate(_lease(max_writes=1), _NOW)
    reg.record_write("loop-1", _NOW)
    assert reg.authorize("loop-1", _NOW) == (False, "write_budget_exhausted")
    assert reg.leases["loop-1"].active is False
    assert reg.audit[-1]["event"] == "revoke"


def test_revoke_is_immediate_and_audited():
    reg = AuthorityRegistry()
    reg.activate(_lease(), _NOW)
    assert reg.revoke("loop-1", "set_failed", _NOW) is True
    assert reg.authorize("loop-1", _NOW) == (False, "lease_revoked")
    assert reg.audit[-1]["reason"] == "set_failed"


def test_load_lease_rejects_malformed_json(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    lease, err = load_lease(bad)
    assert lease is None and err.startswith("invalid_lease")

    good = tmp_path / "lease.json"
    good.write_text(
        '{"intersection_id":"loop-1","operator":"op","shadow_verdict":"DEPLOY_CANDIDATE",'
        '"shadow_report":"shadow.json","shadow_sha256":"abc123",'
        '"max_writes":3,"valid_hours":[9,17]}',
        encoding="utf-8",
    )
    lease, err = load_lease(good)
    assert err == "" and lease.max_writes == 3 and lease.valid_hours == (9, 17)
    assert lease.shadow_report == "shadow.json" and lease.shadow_sha256 == "abc123"


def test_cosign_verification_fails_closed_without_identity(tmp_path):
    ok, detail = verify_cosign_bundle(
        tmp_path / "shadow.json", tmp_path / "shadow.json.bundle", "", "https://issuer"
    )
    assert ok is False and detail == "missing_expected_identity"


def test_cosign_verification_uses_binary_and_rejects_bad_signature(tmp_path, monkeypatch):
    monkeypatch.setattr(authority_module.shutil, "which", lambda _: "/usr/bin/cosign")

    class Result:
        returncode = 1
        stdout = ""
        stderr = "bad signature"

    monkeypatch.setattr(authority_module.subprocess, "run", lambda *_a, **_k: Result())
    ok, detail = verify_cosign_bundle(
        tmp_path / "shadow.json",
        tmp_path / "shadow.json.bundle",
        "https://github.com/Bobbymkr/Traffic-Signal-Project/.github/workflows/ci.yml@refs/heads/main",
        "https://token.actions.githubusercontent.com",
    )
    assert ok is False and detail == "signature_invalid"
