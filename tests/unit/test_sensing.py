"""Independent-sensor agreement: loops are presence authority, camera advisory."""

from adaptive_traffic.config.city_profiles import get_city_profile
from adaptive_traffic.core.analytics.queue_estimator import LaneQueue, QueueEstimate
from adaptive_traffic.core.ports.ntcip_port import NTCIPDetectorStatus
from adaptive_traffic.core.sensing import check_agreement, detector_presence


def _det(detector_id: str, *, occupied=False, fault=False, volume=0, occupancy_pct=0.0):
    return NTCIPDetectorStatus(detector_id, occupied, fault, volume, occupancy_pct)


def _estimate(directions: dict[str, int]) -> QueueEstimate:
    lanes = [
        LaneQueue(f"{d}_0", d, n, n * 4.5, 4.5, 0.9) for d, n in directions.items()
    ]
    return QueueEstimate(
        intersection_id="main",
        timestamp=0.0,
        lanes=lanes,
        by_direction={q.direction: q for q in lanes},
        total_vehicles=sum(directions.values()),
        total_length_m=sum(n * 4.5 for n in directions.values()),
    )


def test_detector_presence_maps_ids_to_approaches():
    statuses = [
        _det("1", occupied=True),
        _det("2", volume=3),
        _det("3", occupancy_pct=10.0),
        _det("4"),
    ]
    present, faulty = detector_presence(statuses)

    assert present == {"north": True, "south": True, "east": True, "west": False}
    assert faulty == []


def test_faulty_detector_is_not_trusted():
    present, faulty = detector_presence([_det("1", occupied=True, fault=True)])

    assert faulty == ["1"]
    assert present["north"] is False


def test_matching_presence_allows_write():
    verdict = check_agreement(_estimate({"south": 3}), [_det("2", occupied=True)])

    assert verdict.allowed is True
    assert verdict.reason == "agree"


def test_disagreeing_sensors_block_write():
    verdict = check_agreement(_estimate({"south": 3}), [_det("1", occupied=True)])

    assert verdict.allowed is False
    assert verdict.reason.startswith("sensor_disagreement")


def test_missing_or_silent_detectors_fail_closed():
    assert check_agreement(_estimate({"south": 3}), []).reason == "no_independent_data"
    verdict = check_agreement(_estimate({}), [_det("2", occupied=True)])
    assert verdict.reason.startswith("sensor_disagreement")
    assert check_agreement(_estimate({}), [_det("2")]).reason == "no_demand"


def test_city_profiles_match_registry_model_class_ids():
    expected = {0: "car", 1: "two_wheeler", 2: "bus", 3: "truck", 4: "cycle", 5: "autorickshaw"}
    for name in ("mumbai", "delhi", "bangalore", "tier2_default"):
        mapping = {int(k): v for k, v in get_city_profile(name).class_mapping.items()}
        assert {k: mapping[k] for k in expected} == expected
