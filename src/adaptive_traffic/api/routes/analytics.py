"""
Analytics and forecasting endpoints
"""

from datetime import datetime, timedelta, timezone

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from adaptive_traffic.config.india_rates import (
    AS_OF,
    BASE_ANNUAL_CO2_TONNES,
    BASE_ANNUAL_FUEL_LITRES,
    BASE_ANNUAL_TIME_HOURS,
    CARBON_INR_PER_TONNE,
    CO2_T_PER_CAR_YEAR,
    VALUE_OF_TIME_INR_PER_HOUR,
    fuel_rates,
)
from adaptive_traffic.config.settings import get_settings
from adaptive_traffic.core.analytics.forecaster import create_predictive_analytics

router = APIRouter()

# Initialize analytics engine
analytics_engine = create_predictive_analytics({})


class ForecastRequest(BaseModel):
    intersection_id: str
    horizon_hours: int = 24


class ScenarioRequest(BaseModel):
    intersection_id: str
    flow_modifiers: dict[str, float]  # direction -> multiplier
    duration_hours: int = 2


class Recommendation(BaseModel):
    type: str
    direction: str
    reason: str
    priority: str
    suggested_extension: int


@router.post("/forecast", response_model=dict)
async def get_forecast(request: ForecastRequest):
    """Get traffic forecast for intersection"""
    try:
        forecast = analytics_engine.get_forecast(request.intersection_id)

        return {
            "intersection_id": request.intersection_id,
            "timestamp": forecast.timestamp.isoformat(),
            "horizon_hours": forecast.horizon_hours,
            "flow_predictions": forecast.flow_predictions,
            "speed_predictions": forecast.speed_predictions,
            "congestion_predictions": forecast.congestion_predictions,
            "confidence_intervals": {
                k: {"lower": v[0], "upper": v[1]} for k, v in forecast.confidence_intervals.items()
            },
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/scenario", response_model=dict)
async def evaluate_scenario(request: ScenarioRequest):
    """Evaluate what-if scenario"""
    scenario = {"flow_modifiers": request.flow_modifiers, "duration_hours": request.duration_hours}

    result = analytics_engine.evaluate_scenario(scenario)
    return result


@router.get("/recommendations/{intersection_id}", response_model=list[Recommendation])
async def get_recommendations(intersection_id: str):
    """Get signal timing recommendations"""
    try:
        recommendations = analytics_engine.get_recommendations(intersection_id)
        return recommendations
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ingest")
async def ingest_sensor_data(intersection_id: str, data: dict):
    """Ingest real-time sensor data"""
    # Add timestamp if not present
    if "timestamp" not in data:
        data["timestamp"] = datetime.now().isoformat()

    # Add intersection_id
    data["intersection_id"] = intersection_id

    # Ingest into analytics engine
    analytics_engine.ingest_sensor_data(intersection_id, data)

    return {"status": "ingested", "intersection_id": intersection_id}


@router.get("/metrics/{intersection_id}")
async def get_metrics(intersection_id: str, window_hours: int = Query(1, ge=1, le=168)):
    """Get traffic metrics for time window (ingested state if available, else illustration)."""
    twin_state = analytics_engine.digital_twin.current_state
    if twin_state and twin_state.get("intersection_id") == intersection_id:
        flows = twin_state.get("flows", {})
        speeds = twin_state.get("speeds", {})
        return {
            "intersection_id": intersection_id,
            "window_hours": window_hours,
            "source": "ingested",
            "avg_flow": flows,
            "avg_speed": speeds,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    return {
        "intersection_id": intersection_id,
        "window_hours": window_hours,
        "source": "illustration",
        "note": "No live sensor data ingested; illustrative placeholder values.",
        "avg_flow": {"north": 450, "south": 420, "east": 380, "west": 350},
        "avg_speed": {"north": 42.5, "south": 44.2, "east": 38.7, "west": 35.1},
        "congestion_level": {"north": 0.65, "south": 0.58, "east": 0.72, "west": 0.78},
        "total_vehicles": 6542,
        "avg_wait_time": 28.5,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/performance/{intersection_id}")
async def get_performance(intersection_id: str, days: int = Query(7, ge=1, le=90)):
    """Get performance analytics (seeded synthetic illustration when no DB wired)."""
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=days)
    rng = np.random.default_rng(42)

    daily_data = []
    current = start_date
    while current <= end_date:
        daily_data.append(
            {
                "date": current.date().isoformat(),
                "avg_wait_time": round(float(25 + rng.normal(0, 5)), 2),
                "throughput": round(float(1800 + rng.normal(0, 100)), 1),
                "congestion_index": round(float(0.5 + rng.normal(0, 0.1)), 3),
                "incidents": max(0, int(rng.normal(1, 1))),
            }
        )
        current += timedelta(days=1)

    return {
        "intersection_id": intersection_id,
        "source": "illustration",
        "note": "Modelled synthetic baseline; no persistent database history wired.",
        "period_days": days,
        "daily_data": daily_data,
        "summary": {
            "avg_wait_time": round(float(np.mean([d["avg_wait_time"] for d in daily_data])), 2),
            "total_throughput": round(float(sum(d["throughput"] for d in daily_data)), 1),
            "avg_congestion": round(float(np.mean([d["congestion_index"] for d in daily_data])), 3),
            "total_incidents": sum(d["incidents"] for d in daily_data),
        },
    }


@router.get("/environmental/{intersection_id}")
async def get_environmental_impact(intersection_id: str):
    """Get modelled environmental & economic impact metrics in Indian units."""
    city = get_settings().city_profile
    petrol_inr, _ = fuel_rates(city)
    fuel_value_inr = round(BASE_ANNUAL_FUEL_LITRES * petrol_inr, 2)
    time_value_inr = round(BASE_ANNUAL_TIME_HOURS * VALUE_OF_TIME_INR_PER_HOUR, 2)
    carbon_value_inr = round(BASE_ANNUAL_CO2_TONNES * CARBON_INR_PER_TONNE, 2)
    return {
        "intersection_id": intersection_id,
        "source": "illustration",
        "city": city,
        "rates_as_of": AS_OF,
        "annual_fuel_savings_litres": BASE_ANNUAL_FUEL_LITRES,
        "annual_co2_reduction_tonnes": BASE_ANNUAL_CO2_TONNES,
        "annual_time_savings_hours": BASE_ANNUAL_TIME_HOURS,
        "annual_fuel_value_inr": fuel_value_inr,
        "annual_time_value_inr": time_value_inr,
        "annual_carbon_value_inr": carbon_value_inr,
        "annual_economic_value_inr": round(fuel_value_inr + time_value_inr, 2),
        "emissions_breakdown_tonnes": {
            "CO2": BASE_ANNUAL_CO2_TONNES,
            "NOx": round(BASE_ANNUAL_CO2_TONNES * 0.008, 3),
            "PM2_5": round(BASE_ANNUAL_CO2_TONNES * 0.001, 3),
            "VOCs": round(BASE_ANNUAL_CO2_TONNES * 0.005, 3),
            "CO": round(BASE_ANNUAL_CO2_TONNES * 0.02, 3),
        },
        "equivalent_cars_removed": round(BASE_ANNUAL_CO2_TONNES / CO2_T_PER_CAR_YEAR),
    }
