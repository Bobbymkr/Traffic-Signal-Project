"""Unit tests for per-junction ROI and homography calibration."""

from pathlib import Path

from adaptive_traffic.config.city_profile import get_city_profile
from adaptive_traffic.core.analytics.calibration import (
    ApproachCalibration,
    JunctionCalibration,
    compute_homography,
    point_in_polygon,
    project_point_meters,
)
from adaptive_traffic.core.analytics.queue_estimator import QueueEstimator
from adaptive_traffic.core.domain import VehicleDetection


def test_compute_homography_and_json_roundtrip(tmp_path: Path):
    # Trapezoid perspective view of a 7m x 30m approach zone
    src_px = [(400.0, 650.0), (880.0, 650.0), (740.0, 250.0), (540.0, 250.0)]
    dst_m = [(0.0, 0.0), (7.0, 0.0), (7.0, 30.0), (0.0, 30.0)]
    H = compute_homography(src_px, dst_m)

    for px, expected in zip(src_px, dst_m):
        xm, ym = project_point_meters(H, px)
        assert abs(xm - expected[0]) < 1e-3
        assert abs(ym - expected[1]) < 1e-3

    cal = JunctionCalibration(
        camera_id="surat_test",
        image_width_px=1280,
        image_height_px=720,
        approaches=[
            ApproachCalibration(
                direction="north",
                lane_idx=0,
                roi_polygon=src_px,
                homography=H,
            )
        ],
    )
    out = tmp_path / "cal.json"
    cal.to_json(out)
    loaded = JunctionCalibration.from_json(out)
    assert loaded.camera_id == "surat_test"
    assert len(loaded.approaches) == 1
    assert point_in_polygon((640.0, 450.0), loaded.approaches[0].roi_polygon)
    assert not point_in_polygon((50.0, 50.0), loaded.approaches[0].roi_polygon)


def test_queue_estimator_uses_calibrated_roi_and_ignores_outside_boxes():
    src_px = [(400.0, 650.0), (880.0, 650.0), (740.0, 250.0), (540.0, 250.0)]
    dst_m = [(0.0, 0.0), (7.0, 0.0), (7.0, 30.0), (0.0, 30.0)]
    H = compute_homography(src_px, dst_m)
    cal = JunctionCalibration(
        camera_id="cam_n",
        image_width_px=1280,
        image_height_px=720,
        approaches=[
            ApproachCalibration(
                direction="north",
                lane_idx=0,
                roi_polygon=src_px,
                homography=H,
            )
        ],
    )
    est = QueueEstimator(get_city_profile("tier2_default"), calibration=cal)
    inside = VehicleDetection(
        class_id=0,
        class_name="car",
        confidence=0.92,
        bbox=(600, 450, 680, 580),
        center=(640, 515),
    )
    outside = VehicleDetection(
        class_id=0,
        class_name="car",
        confidence=0.95,
        bbox=(20, 20, 90, 90),
        center=(55, 55),
    )
    res = est.estimate_from_detections([inside, outside])
    assert res.total_vehicles == 1
    assert set(res.by_direction) == {"north"}
    assert res.detections_total == 2 and res.detections_matched == 1
