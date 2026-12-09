"""Signals API: lazy defaults, Surat-bounds validation, no-500 timing writes."""

from fastapi.testclient import TestClient

from adaptive_traffic.api.main import create_app
from adaptive_traffic.api.routes import signals as routes
from adaptive_traffic.config.settings import Settings

client = TestClient(create_app())
BASE = "/api/v1/signals"


def setup_function(_):
    routes.signals_db.clear()


def test_unknown_signal_gets_live_default_not_404():
    r = client.get(f"{BASE}/demo-1")
    assert r.status_code == 200
    assert r.json()["signal_id"] == "demo-1"


def test_timing_write_returns_200_with_last_timing():
    r = client.post(
        f"{BASE}/demo-1/timing", json={"signal_id": "demo-1", "green_times": {"NS": 30, "EW": 25}}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["last_timing"]["green_times"] == {"NS": 30.0, "EW": 25.0}
    assert body["updated_at"] is not None
    assert body["queues"] == {}  # queues stay vehicle counts


def test_out_of_bounds_green_rejected_422():
    r = client.post(f"{BASE}/demo-1/timing", json={"signal_id": "demo-1", "green_times": {"NS": 5}})
    assert r.status_code == 422
    r = client.post(
        f"{BASE}/demo-1/timing", json={"signal_id": "demo-1", "green_times": {"NS": 200}}
    )
    assert r.status_code == 422
    r = client.post(f"{BASE}/demo-1/timing", json={"signal_id": "demo-1", "green_times": {}})
    assert r.status_code == 422


def test_production_direct_timing_is_disabled(monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: Settings(environment="production", api_key="secret", allow_direct_timing=False),
    )
    r = client.post(
        f"{BASE}/demo-1/timing", json={"signal_id": "demo-1", "green_times": {"NS": 30}}
    )
    assert r.status_code == 403


def test_production_spat_requires_api_key(monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_settings",
        lambda: Settings(environment="production", api_key="secret", allow_direct_timing=True),
    )
    r = client.post(
        f"{BASE}/demo-1/v2x/spat",
        json={"signal_id": "demo-1", "current_phase": 1, "phase_timer": 0.0},
    )
    assert r.status_code == 401


def test_ntcip_adapter_dependency_is_per_request(monkeypatch):
    made = []

    class FakeAdapter:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    monkeypatch.setattr(
        routes,
        "create_ntcip_adapter",
        lambda _config, mock=False: made.append(FakeAdapter()) or made[-1],
    )

    first = routes.get_ntcip_adapter()
    a1 = next(first)
    second = routes.get_ntcip_adapter()
    a2 = next(second)

    assert a1 is not a2
    first.close()
    second.close()
    assert a1.closed and a2.closed


def test_health_and_ntcip_timings_answer_on_fresh_box():
    assert client.get(f"{BASE}/demo-1/health").status_code == 200
    assert client.get(f"{BASE}/demo-1/ntcip/timing").status_code == 200
