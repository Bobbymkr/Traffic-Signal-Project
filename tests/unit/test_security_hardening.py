"""Security hardening contracts: production profile, auth, lease trust."""

from datetime import datetime
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from adaptive_traffic.api.auth import api_key_valid
from adaptive_traffic.api.main import create_app
from adaptive_traffic.api.routes import detection as detection_routes
from adaptive_traffic.api.routes import signals as signal_routes
from adaptive_traffic.config.settings import Settings, validate_production_profile
from adaptive_traffic.core.authority import (
    AuthorityLease,
    AuthorityRegistry,
    lease_identity_trusted,
)

ROOT = Path(__file__).resolve().parents[2]
STRONG_PROD = dict(
    environment="production",
    controller_type="fixed",
    secret_key="s" * 32,
    api_key="k" * 16,
    cors_origins=["https://ops.example.com"],
    ntcip_snmp_user="ops",
    ntcip_snmp_auth_key="a" * 16,
    ntcip_snmp_priv_key="p" * 16,
)


def test_production_profile_rejects_unsafe_defaults():
    problems = validate_production_profile(Settings(environment="production"))
    assert any("secret_key" in p for p in problems)
    assert any("api_key" in p for p in problems)
    assert any("cors_origins" in p for p in problems)
    assert any("SNMPv3" in p for p in problems)


def test_production_profile_accepts_strong_config():
    assert validate_production_profile(Settings(**STRONG_PROD)) == []
    dormant = Settings(**{**STRONG_PROD, "controller_type": "dqn"})
    assert any("dormant" in p for p in validate_production_profile(dormant))


def test_api_key_comparison_requires_exact_nonempty_key():
    assert api_key_valid("secret", "secret")
    assert not api_key_valid("wrong", "secret")
    assert not api_key_valid("", "")
    assert not api_key_valid(None, "secret")


def test_timing_plans_require_key_in_production(monkeypatch):
    monkeypatch.setattr(signal_routes, "get_settings", lambda: Settings(**STRONG_PROD))
    signal_routes.timing_plans_db.clear()
    client = TestClient(create_app())
    plan = {"plan_id": "p1", "name": "Plan", "cycle_length": 120, "phases": []}
    assert client.post("/api/v1/signals/plans/", json=plan).status_code == 401
    created = client.post("/api/v1/signals/plans/", json=plan, headers={"X-API-Key": "k" * 16})
    assert created.status_code == 200


def test_timing_cycle_must_cover_all_phases():
    client = TestClient(create_app())
    response = client.post(
        "/api/v1/signals/demo-1/timing",
        json={
            "signal_id": "demo-1",
            "green_times": {"NS": 30, "EW": 30},
            "cycle_length": 10,
        },
    )
    assert response.status_code == 422


def test_detection_rate_limiter_blocks_after_budget():
    detection_routes._rate_buckets.clear()
    results = [detection_routes._rate_allow("203.0.113.9", now=1000.0) for _ in range(181)]
    assert results[179] is True
    assert results[180] is False
    assert detection_routes._rate_allow("203.0.113.9", now=1061.0) is True


def test_lease_identity_must_match_pinned_trust():
    lease = AuthorityLease(
        intersection_id="loop-1",
        operator="ops",
        shadow_verdict="DEPLOY_CANDIDATE",
        expected_identity="attacker@example.com",
        expected_oidc_issuer="https://token.actions.githubusercontent.com",
    )
    ok, detail = lease_identity_trusted(
        lease,
        ["repo/.github/workflows/cd.yml@refs/tags/v0.2.0"],
        "https://token.actions.githubusercontent.com",
    )
    assert not ok and detail == "cosign_identity_not_trusted"
    lease.expected_identity = "repo/.github/workflows/cd.yml@refs/tags/v0.2.0"
    ok, _ = lease_identity_trusted(
        lease,
        ["repo/.github/workflows/cd.yml@refs/tags/v0.2.0"],
        "https://token.actions.githubusercontent.com",
    )
    assert ok


def test_lease_expiry_handles_timezone_aware_deadlines():
    now = datetime(2026, 12, 11, 11, 0)
    future = "2026-12-11T12:00:00+00:00"
    past = "2026-12-11T10:00:00+00:00"
    registry = AuthorityRegistry()
    base = dict(
        intersection_id="loop-1",
        operator="ops",
        shadow_verdict="DEPLOY_CANDIDATE",
        max_writes=2,
        valid_hours=(10, 12),
    )
    assert registry.activate(AuthorityLease(**base, expires_at=future), now) == "ok"
    assert (
        AuthorityRegistry().activate(AuthorityLease(**base, expires_at=past), now)
        == "lease_expired"
    )


def test_compose_has_no_default_passwords_or_public_data_ports():
    text = (ROOT / "configs/docker/docker-compose.yml").read_text(encoding="utf-8")
    assert "securepassword123" not in text
    assert "admin123" not in text
    assert "POSTGRES_PASSWORD:?" in text
    assert "GRAFANA_PASSWORD:?" in text
    assert '"127.0.0.1:5432:5432"' in text
    assert '"127.0.0.1:6379:6379"' in text


def test_unknown_bsm_coordinates_are_dropped():
    import struct

    from adaptive_traffic.adapters.j2735 import J2735Adapter

    adapter = J2735Adapter({})
    payload = bytearray(24)
    struct.pack_into("!I", payload, 1, 7)
    struct.pack_into("!i", payload, 5, 9_876_543_210 % (2**31))  # > 90 deg in 1e7 units
    struct.pack_into("!i", payload, 9, 0)
    struct.pack_into("!H", payload, 13, 0)
    struct.pack_into("!H", payload, 15, 0)
    assert adapter._decode_bsm(bytes(payload)) is None


def test_video_test_resolve_input_confines_paths():
    from adaptive_traffic.ui.views.video_test import REPO, VIDEO_EXTS, _resolve_input

    assert _resolve_input("configs/device.yaml", VIDEO_EXTS) is None  # suffix allowlist
    assert _resolve_input("pyproject.toml", {".json"}) is None
    assert _resolve_input(str(REPO.parent / "outside.mp4"), VIDEO_EXTS) is None  # traversal
    assert _resolve_input("../outside.mp4", VIDEO_EXTS) is None
    assert _resolve_input("data/video_inputs/sample_trafficcam.mp4", VIDEO_EXTS) is not None
    assert _resolve_input("configs/device.yaml", {".yaml"}) is not None


def test_j2735_bsm_socket_binds_loopback_by_default():
    from adaptive_traffic.adapters.j2735 import J2735Adapter

    adapter = J2735Adapter({})
    assert adapter.bind_ip == "127.0.0.1"
    sock = adapter._create_bsm_socket()
    try:
        assert sock.getsockname()[0] == "127.0.0.1"
    finally:
        sock.close()
    assert J2735Adapter({"j2735_bind_ip": "0.0.0.0"}).bind_ip == "0.0.0.0"


def test_stmp_ignores_responses_from_other_senders():
    import struct as _struct

    from adaptive_traffic.adapters.ntcip_stmp import NTCIP1202STMPAdapter

    adapter = NTCIP1202STMPAdapter(
        {
            "ntcip_controller_ip": "127.0.0.1",
            "ntcip_stmp_port": 5000,
            "ntcip_timeout": 0.1,
            "ntcip_max_retries": 1,
        }
    )
    adapter._transaction_id = 41
    good = bytes([1, 0x42, 0]) + _struct.pack("!H", 42) + bytes([6]) + b"public"

    class FakeSocket:
        def __init__(self):
            self.responses = [(good, ("10.9.9.9", 5000)), (good, ("127.0.0.1", 5000))]
            self.sends = 0

        def sendto(self, data, addr):
            self.sends += 1

        def recvfrom(self, size):
            return self.responses.pop(0)

    fake = FakeSocket()
    adapter._socket = fake
    assert adapter._send_stmp_request(adapter.STMP_GET_REQUEST, []) == good
    assert fake.sends == 1


def test_oversized_image_is_rejected_before_decode():
    import cv2
    import numpy as np

    ok, encoded = cv2.imencode(".png", np.zeros((4400, 5000, 3), dtype=np.uint8))
    assert ok
    with pytest.raises(HTTPException) as exc:
        detection_routes._decode_image(encoded.tobytes())
    assert exc.value.status_code == 413
