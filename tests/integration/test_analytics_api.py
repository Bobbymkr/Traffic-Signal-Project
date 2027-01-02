"""Analytics API truth, Indian units, and UI-documented contract tests."""

import re

from fastapi.testclient import TestClient

from adaptive_traffic.api.main import app
from adaptive_traffic.api.routes.analytics import analytics_engine
from adaptive_traffic.api.routes.signals import SignalTimingUpdate


def test_environmental_endpoint_uses_indian_units_only():
    client = TestClient(app)
    res = client.get("/api/v1/analytics/environmental/main")
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "illustration"
    assert "annual_fuel_savings_litres" in body
    assert "annual_economic_value_inr" in body
    assert "annual_co2_reduction_tonnes" in body
    for key in body:
        assert not re.search(r"(_gal|_usd)$", key), f"unexpected US unit key: {key}"


def test_metrics_endpoint_distinguishes_illustration_and_ingested():
    analytics_engine.digital_twin.current_state = {}
    client = TestClient(app)

    res = client.get("/api/v1/analytics/metrics/ix-test")
    assert res.status_code == 200
    assert res.json()["source"] == "illustration"

    ingest = client.post(
        "/api/v1/analytics/ingest?intersection_id=ix-test",
        json={"flows": {"north": 620.0}, "speeds": {"north": 31.5}},
    )
    assert ingest.status_code == 200

    res_after = client.get("/api/v1/analytics/metrics/ix-test")
    assert res_after.status_code == 200
    assert res_after.json()["source"] == "ingested"
    assert res_after.json()["avg_flow"] == {"north": 620.0}
    analytics_engine.digital_twin.current_state = {}


def test_performance_endpoint_tags_illustration_and_is_deterministic():
    client = TestClient(app)
    r1 = client.get("/api/v1/analytics/performance/main?days=3")
    r2 = client.get("/api/v1/analytics/performance/main?days=3")
    assert r1.status_code == 200
    assert r1.json()["source"] == "illustration"
    assert r1.json()["daily_data"] == r2.json()["daily_data"]


def test_documented_timing_example_matches_schema():
    payload = {
        "signal_id": "1",
        "green_times": {"north": 30, "south": 30, "east": 20, "west": 20},
        "yellow_time": 5,
        "all_red_time": 2,
    }
    model = SignalTimingUpdate(**payload)
    assert model.signal_id == "1"
