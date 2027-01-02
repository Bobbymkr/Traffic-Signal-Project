"""Production-profile API boot, auth gates, and container contract tests."""

from pathlib import Path

from fastapi.testclient import TestClient

from adaptive_traffic.api import main as api_main
from adaptive_traffic.config.settings import Settings, validate_production_profile

REPO = Path(__file__).resolve().parents[2]


def _prod_settings() -> Settings:
    return Settings(
        environment="production",
        secret_key="a" * 40,
        api_key="b" * 24,
        cors_origins=["http://localhost:8501"],
        allow_direct_timing=False,
        controller_type="fixed",
        ntcip_snmp_version=3,
        ntcip_snmp_user="atst_snmp",
        ntcip_snmp_auth_key="auth-secret-key-1234",
        ntcip_snmp_priv_key="priv-secret-key-1234",
    )


def test_production_profile_boots_cleanly_and_enforces_auth(monkeypatch):
    prod = _prod_settings()
    assert validate_production_profile(prod) == []
    monkeypatch.setattr(api_main, "get_settings", lambda: prod)
    monkeypatch.setattr("adaptive_traffic.api.auth.get_settings", lambda: prod)
    monkeypatch.setattr("adaptive_traffic.api.routes.signals.get_settings", lambda: prod)
    monkeypatch.setattr("adaptive_traffic.api.routes.health.get_settings", lambda: prod)

    app = api_main.create_app()
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/metrics").status_code == 401
        assert client.get("/api/v1/analytics/environmental/main").status_code == 401

        auth_headers = {"X-API-Key": prod.api_key}
        assert client.get("/api/v1/metrics", headers=auth_headers).status_code == 200
        env_res = client.get("/api/v1/analytics/environmental/main", headers=auth_headers)
        assert env_res.status_code == 200
        assert "annual_fuel_savings_litres" in env_res.json()

        timing_res = client.post(
            "/api/v1/signals/1/timing",
            headers=auth_headers,
            json={"signal_id": "1", "green_times": {"north": 20, "south": 20}},
        )
        assert timing_res.status_code == 403


def test_dockerfile_uses_single_worker_and_copies_city_configs():
    dockerfile = (REPO / "configs" / "docker" / "Dockerfile").read_text(encoding="utf-8")
    assert '"--workers", "1"' in dockerfile
    assert "COPY configs/ ./configs/" in dockerfile
