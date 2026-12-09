"""Unit tests for video/RTSP stream runner and phase-end sampling."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from adaptive_traffic.adapters import create_ntcip_adapter
from adaptive_traffic.config.city_profile import get_city_profile
from adaptive_traffic.core.analytics.queue_estimator import QueueEstimator
from adaptive_traffic.core.closed_loop import create_loop
from adaptive_traffic.core.domain import DetectionResult, VehicleDetection
from adaptive_traffic.core.pipeline import StagedPipeline
from adaptive_traffic.core.video_runner import _redact_source, run_video_stream, should_sample_frame


class _FakeDetector:
    def detect(self, frame: np.ndarray) -> DetectionResult:
        h, w = frame.shape[:2]
        return DetectionResult(
            frame_id=0,
            timestamp=0.0,
            detections=[
                VehicleDetection(
                    class_id=0,
                    class_name="car",
                    confidence=0.9,
                    bbox=(20, 350, 90, 420),
                    center=(55, 385),
                )
            ],
            processing_time=0.002,
            image_shape=(h, w),
        )


def _write_test_video(path: Path, n_frames: int = 12, fps: float = 4.0) -> Path:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (640, 480))
    assert writer.isOpened()
    for i in range(n_frames):
        frame = np.full((480, 640, 3), fill_value=(i * 15) % 255, dtype=np.uint8)
        writer.write(frame)
    writer.release()
    return path


def test_rtsp_userinfo_is_redacted():
    assert _redact_source("rtsp://admin:secret@192.168.1.10/stream1") == (
        "rtsp://192.168.1.10/stream1"
    )
    assert _redact_source(0) == "0"
    assert _redact_source("clip.mp4") == "clip.mp4"


def test_should_sample_frame_phase_end_window():
    # 30s cycle, 5s detection window before phase close -> samples t in [25, 30)
    assert not should_sample_frame(10.0, cycle_s=30.0, detection_time_s=5.0)
    assert not should_sample_frame(24.9, cycle_s=30.0, detection_time_s=5.0)
    assert should_sample_frame(25.0, cycle_s=30.0, detection_time_s=5.0)
    assert should_sample_frame(29.5, cycle_s=30.0, detection_time_s=5.0)
    assert should_sample_frame(56.0, cycle_s=30.0, detection_time_s=5.0)
    # Disabled window allows all frames
    assert should_sample_frame(10.0, cycle_s=None, detection_time_s=None)


def test_run_video_stream_closed_loop_and_stride(tmp_path: Path):
    clip = _write_test_video(tmp_path / "sample.mp4", n_frames=10, fps=5.0)
    profile = get_city_profile("tier2_default")
    pipe = StagedPipeline(_FakeDetector(), QueueEstimator(profile))
    sim, ix_id = create_loop(city_profile=profile)
    stmp = create_ntcip_adapter({"ntcip_controller_ip": "127.0.0.1"}, mock=True)

    summary = run_video_stream(
        str(clip),
        pipe,
        sim=sim,
        intersection_id=ix_id,
        stmp=stmp,
        stride=2,
        max_frames=4,
    )
    assert summary.frames_sampled == 4
    assert summary.total_detections == 4
    # Change-only gate: first frame writes, the three identical plans are held.
    assert summary.actuated_count == 1
    assert len(summary.decisions) == 4
    assert [d["actuated"] for d in summary.decisions] == [True, False, False, False]
    d = summary.summary_dict()
    assert d["avg_detect_ms"] >= 0.0
    assert d["avg_estimate_ms"] >= 0.0


def test_run_video_stream_phase_end_filtering(tmp_path: Path):
    # 12 frames at 2 fps = 6s total; cycle=4s, detection_time=1s -> t in [3,4) -> idx 6,7
    clip = _write_test_video(tmp_path / "window.mp4", n_frames=12, fps=2.0)
    profile = get_city_profile("tier2_default")
    pipe = StagedPipeline(_FakeDetector(), QueueEstimator(profile))

    summary = run_video_stream(
        str(clip),
        pipe,
        cycle_s=4.0,
        detection_time_s=1.0,
    )
    assert summary.frames_read == 12
    assert summary.frames_sampled == 2


def test_run_video_stream_missing_file_raises(tmp_path: Path):
    profile = get_city_profile("tier2_default")
    pipe = StagedPipeline(_FakeDetector(), QueueEstimator(profile))
    with pytest.raises(FileNotFoundError):
        run_video_stream(str(tmp_path / "missing.mp4"), pipe)
