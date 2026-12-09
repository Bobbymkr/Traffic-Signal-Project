"""Live video / RTSP runner feeding StagedPipeline and closed_loop.run_frame.

Supports recorded video files (.mp4/.avi) and RTSP camera URLs with bounded
drop-oldest buffering, frame striding, and optional phase-end sampling
(capturing frames during the final ``detection_time_s`` seconds of a phase).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Union
from urllib.parse import urlsplit, urlunsplit

import cv2

from adaptive_traffic.core.closed_loop import run_frame
from adaptive_traffic.core.pipeline import StagedPipeline

logger = logging.getLogger(__name__)


@dataclass
class VideoRunSummary:
    """Measured counts and per-stage timings from one video/RTSP run."""

    source: str
    frames_read: int = 0
    frames_sampled: int = 0
    frames_dropped: int = 0
    total_detections: int = 0
    actuated_count: int = 0
    reconnects: int = 0
    stage_ms: list[dict[str, float]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)

    def summary_dict(self) -> dict[str, Any]:
        detect_ms = [s["detect"] for s in self.stage_ms if "detect" in s]
        est_ms = [s["estimate"] for s in self.stage_ms if "estimate" in s]
        dec_ms = [s["decide"] for s in self.stage_ms if "decide" in s]
        return {
            "source": self.source,
            "frames_read": self.frames_read,
            "frames_sampled": self.frames_sampled,
            "frames_dropped": self.frames_dropped,
            "total_detections": self.total_detections,
            "actuated_count": self.actuated_count,
            "reconnects": self.reconnects,
            "avg_detect_ms": round(sum(detect_ms) / len(detect_ms), 3) if detect_ms else 0.0,
            "avg_estimate_ms": round(sum(est_ms) / len(est_ms), 3) if est_ms else 0.0,
            "avg_decide_ms": round(sum(dec_ms) / len(dec_ms), 3) if dec_ms else 0.0,
            "held_count": sum(1 for d in self.decisions if d.get("actuation") == "held"),
            "failed_count": sum(1 for d in self.decisions if d.get("actuation") == "failed"),
            "authority_states": sorted(
                {d.get("authority", "not_configured") for d in self.decisions}
            ),
        }


def should_sample_frame(
    elapsed_s: float,
    cycle_s: Optional[float],
    detection_time_s: Optional[float],
) -> bool:
    """Return True if elapsed_s falls inside the final detection_time_s of a cycle.

    When cycle_s or detection_time_s is None/non-positive, every frame passes
    the phase-window gate.
    """
    if not cycle_s or not detection_time_s or cycle_s <= 0 or detection_time_s <= 0:
        return True
    pos_in_cycle = elapsed_s % cycle_s
    remaining = cycle_s - pos_in_cycle
    return remaining <= detection_time_s


def _redact_source(source: Union[str, int]) -> str:
    """Strip userinfo from RTSP/HTTP URLs before logging or reporting."""
    text = str(source)
    if "://" not in text:
        return text
    parts = urlsplit(text)
    if "@" not in parts.netloc:
        return text
    host = parts.netloc.rsplit("@", 1)[1]
    return urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))


def _is_stream_url(source: str) -> bool:
    lower = source.lower()
    return lower.startswith(("rtsp://", "rtsps://", "http://", "https://"))


def _open_capture(source: Union[str, int]) -> cv2.VideoCapture:
    if isinstance(source, str) and not _is_stream_url(source):
        path = Path(source)
        if not path.exists():
            raise FileNotFoundError(f"Video file not found: {source}")
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"Could not open video source: {source}")
    return cap


def run_video_stream(
    source: Union[str, int],
    pipeline: StagedPipeline,
    *,
    sim: Any = None,
    intersection_id: Optional[str] = None,
    stmp: Any = None,
    max_frames: Optional[int] = None,
    stride: int = 1,
    detection_time_s: Optional[float] = None,
    cycle_s: Optional[float] = None,
    reconnect_attempts: int = 2,
    reconnect_delay_s: float = 0.25,
    on_frame: Optional[Callable[[int, Any, Any], None]] = None,
    shadow: bool = False,
) -> VideoRunSummary:
    """Read frames from a file/RTSP source and execute the traffic pipeline."""
    if stride < 1:
        raise ValueError("stride must be >= 1")

    source_str = str(source)
    report_source = _redact_source(source)
    is_stream = isinstance(source, int) or _is_stream_url(source_str)
    cap = _open_capture(source)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if fps <= 0:
        fps = 25.0

    summary = VideoRunSummary(source=report_source)
    closed_loop_enabled = sim is not None and intersection_id is not None and stmp is not None
    attempts_left = reconnect_attempts if is_stream else 0

    try:
        while max_frames is None or summary.frames_sampled < max_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                if attempts_left > 0:
                    attempts_left -= 1
                    summary.reconnects += 1
                    logger.warning("Stream read failed for %s; reconnecting...", report_source)
                    cap.release()
                    time.sleep(reconnect_delay_s)
                    try:
                        cap = _open_capture(source)
                        continue
                    except RuntimeError:
                        continue
                break

            idx = summary.frames_read
            summary.frames_read += 1
            if idx % stride != 0:
                continue

            elapsed_s = idx / fps
            if not should_sample_frame(elapsed_s, cycle_s, detection_time_s):
                continue

            summary.frames_sampled += 1
            if closed_loop_enabled:
                outcome = run_frame(pipeline, sim, intersection_id, stmp, frame, shadow=shadow)
                stage_ms = outcome["stage_ms"]
                det_count = int(outcome["detected"])
                if outcome["actuated"]:
                    summary.actuated_count += 1
                summary.decisions.append(
                    {
                        "frame_idx": idx,
                        "phase": outcome["phase"],
                        "greens": dict(outcome["greens"]),
                        "mode": outcome["mode"],
                        "cycle_length": outcome["cycle_length"],
                        "actuated": outcome["actuated"],
                        "actuation": outcome.get("actuation"),
                        "gate_reason": outcome.get("gate_reason"),
                        "sensing": outcome.get("sensing"),
                        "authority": outcome.get("authority", "not_configured"),
                        "roi_miss_ratio": outcome.get("roi_miss_ratio", 0.0),
                    }
                )
                result_obj: Any = outcome
            else:
                pipeline.submit(frame)
                drained = pipeline.drain(limit=1)
                if not drained:
                    continue
                stage = drained[0]
                stage_ms = stage.stage_ms
                raw_dets = stage.detections
                dets = raw_dets.detections if hasattr(raw_dets, "detections") else (raw_dets or [])
                det_count = len(dets)
                result_obj = stage

            summary.total_detections += det_count
            summary.stage_ms.append(dict(stage_ms))
            if on_frame is not None:
                on_frame(idx, frame, result_obj)
    finally:
        cap.release()

    summary.frames_dropped = pipeline.buffer.dropped
    return summary
