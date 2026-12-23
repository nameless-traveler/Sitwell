"""Posture: a personal baseline, two measurements, and detectors that raise steady events.

All measurements use the 21 keypoints in normalized image coordinates (x right, y down).
They are relative to your own baseline, so they do not depend on where the camera sits.

- Too close: your face looks bigger than at baseline. The larger of the width and height ratios
  is used, so turning or tilting your head (which shrinks only one of them) does not trigger it.
- Slouch: the gap between the middle of your face and your shoulder line, measured in shoulder
  widths, shrinks compared with baseline (head dropping, shoulders rising).
"""

from __future__ import annotations

import json
import math
import os
import statistics
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from sitwell import paths
from sitwell.config import PostureConfig
from sitwell.keypoints import Observation

MIN_FRAMES = 8  # a calibration needs at least this many usable frames
MIN_FRACTION = 0.6  # ...and at least this share of all frames in its window
MAX_SPREAD = 0.08  # ...and the measurements must stay steady (relative spread)


class CalibrationError(ValueError):
    """Calibration failed, or no usable baseline exists."""


# --- measurements -------------------------------------------------------------------------


@dataclass(frozen=True)
class Measure:
    face_width: float | None
    face_height: float | None
    neck_ratio: float | None


def measure(obs: Observation) -> Measure:
    width = height = neck = None
    if obs.face_found:
        w = abs(float(obs.point("cheek_left")[0] - obs.point("cheek_right")[0]))
        h = abs(float(obs.point("chin")[1] - obs.point("forehead")[1]))
        if w > 1e-6 and h > 1e-6:
            width, height = w, h
            left, right = obs.point("shoulder_left"), obs.point("shoulder_right")
            shoulders_seen = not (np.isnan(left[:2]).any() or np.isnan(right[:2]).any())
            shoulder_width = abs(float(left[0] - right[0])) if shoulders_seen else 0.0
            if shoulders_seen and shoulder_width > 1e-3:
                face_centre_y = float(obs.point("forehead")[1] + obs.point("chin")[1]) / 2
                shoulder_y = float(left[1] + right[1]) / 2
                neck = (shoulder_y - face_centre_y) / shoulder_width
    return Measure(width, height, neck)


# --- baseline -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Baseline:
    face_width: float
    face_height: float
    neck_ratio: float | None  # None when the shoulders were not visible while calibrating
    frames_used: int = 0
    frames_total: int = 0
    created: str = ""


def _relative_spread(values: list[float]) -> float:
    middle = statistics.median(values)
    return statistics.median(abs(v - middle) for v in values) / middle if middle else math.inf


def calibrate(observations: Iterable[Observation], config: PostureConfig) -> Baseline:
    """Build a baseline from the first `calibration_seconds` of observations."""
    measures: list[Measure] = []
    start = None
    for obs in observations:
        if start is None:
            start = obs.t
        if obs.t - start > config.calibration_seconds:
            break
        measures.append(measure(obs))
    total = len(measures)
    if total == 0:
        raise CalibrationError("no frames were received")
    seen = [m for m in measures if m.face_width is not None and m.face_height is not None]
    if len(seen) < MIN_FRAMES or len(seen) < MIN_FRACTION * total:
        raise CalibrationError(
            f"your face was found in only {len(seen)} of {total} frames: "
            "face the camera in good light and try again"
        )
    widths = [m.face_width for m in seen]
    heights = [m.face_height for m in seen]
    if _relative_spread(widths) > MAX_SPREAD or _relative_spread(heights) > MAX_SPREAD:
        raise CalibrationError("you moved too much while calibrating: hold still and try again")
    necks = [m.neck_ratio for m in seen if m.neck_ratio is not None]
    neck = None
    if len(necks) >= MIN_FRAMES and len(necks) >= MIN_FRACTION * total:
        if _relative_spread(necks) > MAX_SPREAD:
            raise CalibrationError("you moved too much while calibrating: hold still and try again")
        neck = statistics.median(necks)
    return Baseline(
        face_width=statistics.median(widths),
        face_height=statistics.median(heights),
        neck_ratio=neck,
        frames_used=len(seen),
        frames_total=total,
    )


_FORMAT = "sitwell-baseline"
_VERSION = 1


def baseline_path() -> Path:
    override = os.environ.get("SITWELL_BASELINE")
    return Path(override).expanduser() if override else paths.data_dir() / "baseline.json"


def save_baseline(path: Path, baseline: Baseline) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"format": _FORMAT, "version": _VERSION, **baseline.__dict__}
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_baseline(path: Path) -> Baseline:
    if not path.is_file():
        raise CalibrationError(f"no baseline at {path}: run `sitwell calibrate` first")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != _FORMAT or data.get("version") != _VERSION:
            raise ValueError("not a Sitwell baseline of this version")
        return Baseline(
            face_width=float(data["face_width"]),
            face_height=float(data["face_height"]),
            neck_ratio=None if data["neck_ratio"] is None else float(data["neck_ratio"]),
            frames_used=int(data.get("frames_used", 0)),
            frames_total=int(data.get("frames_total", 0)),
            created=str(data.get("created", "")),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CalibrationError(
            f"{path}: unreadable baseline ({exc}); run `sitwell calibrate`"
        ) from exc


# --- detectors ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Event:
    """A detector changed state: `active` True when raised, False when cleared."""

    detector: str
    t: float
    active: bool
    value: float | None  # the smoothed measurement at that moment (None if tracking was lost)
    raw: float | None = None  # the reading of that exact frame, without smoothing


class Detector:
    """Smooths a measurement, then raises an event only once bad posture has lasted long enough.

    Two thresholds give hysteresis: a value must be clearly bad to count against you and clearly
    good to count as recovered; anything in between resets whichever streak was running.
    """

    def __init__(
        self,
        name: str,
        is_bad: Callable[[float], bool],
        is_good: Callable[[float], bool],
        config: PostureConfig,
    ) -> None:
        self.name = name
        self._is_bad = is_bad
        self._is_good = is_good
        self._cfg = config
        self.active = False
        self.value: float | None = None  # the smoothed measurement
        self.raw: float | None = None  # the latest frame's own reading
        self._last_seen: float | None = None
        self._since: float | None = None  # when the current bad (or good) streak began

    def _lose_track(self, t: float) -> Event | None:
        was_active = self.active
        self.active = False
        self.value = None
        self._last_seen = None
        self._since = None
        return Event(self.name, t, False, None) if was_active else None

    def update(self, t: float, raw: float | None) -> Event | None:
        cfg = self._cfg
        self.raw = raw
        if raw is None:
            if self._last_seen is not None and t - self._last_seen > cfg.gap_seconds:
                return self._lose_track(t)
            return None
        if self.value is None or self._last_seen is None or t - self._last_seen > cfg.gap_seconds:
            self.value = raw
            self._since = None
        else:
            alpha = 1 - math.exp(-(t - self._last_seen) / cfg.smooth_seconds)
            self.value += alpha * (raw - self.value)
        self._last_seen = t
        value = self.value
        if not self.active:
            if self._is_bad(value):
                self._since = t if self._since is None else self._since
                if t - self._since >= cfg.bad_seconds:
                    self.active, self._since = True, None
                    return Event(self.name, t, True, value, raw)
            else:
                self._since = None
        elif self._is_good(value):
            self._since = t if self._since is None else self._since
            if t - self._since >= cfg.recover_seconds:
                self.active, self._since = False, None
                return Event(self.name, t, False, value, raw)
        else:
            self._since = None
        return None


class PostureMonitor:
    """Feeds each observation to the slouch and too-close detectors."""

    def __init__(self, baseline: Baseline, config: PostureConfig) -> None:
        self._baseline = baseline
        self.close = Detector(
            "too_close",
            lambda v: v >= config.close_ratio,
            lambda v: v <= config.close_recover,
            config,
        )
        self.slouch: Detector | None = None
        if baseline.neck_ratio:
            self.slouch = Detector(
                "slouch",
                lambda v: v <= 1 - config.slouch_drop,
                lambda v: v >= 1 - config.slouch_recover,
                config,
            )

    def update(self, obs: Observation) -> list[Event]:
        m = measure(obs)
        size = None
        if m.face_width is not None and m.face_height is not None:
            size = max(
                m.face_width / self._baseline.face_width,
                m.face_height / self._baseline.face_height,
            )
        events = []
        if self.slouch is not None:
            neck = None if m.neck_ratio is None else m.neck_ratio / self._baseline.neck_ratio
            events.append(self.slouch.update(obs.t, neck))
        events.append(self.close.update(obs.t, size))
        return [event for event in events if event is not None]

    def limits_line(self, config: PostureConfig) -> str:
        """The trigger points, so a reading on screen can be compared with them."""
        slouch = f"neck at {(1 - config.slouch_drop) * 100:.0f}% of baseline or less"
        close = f"face {config.close_ratio:.2f}x baseline or more"
        return (
            f"limits      slouch: {slouch} | too_close: {close} | held for {config.bad_seconds:g} s"
        )

    def status_line(self, t: float) -> str:
        """This frame's readings, with the smoothed average the detectors act on."""
        if self.slouch is None:
            neck = "off (no shoulders at calibration)"
            slouch_state = "off"
        else:
            raw, average = self.slouch.raw, self.slouch.value
            neck = "n/a"
            if raw is not None and average is not None:
                neck = f"{raw * 100:.0f}% (avg {average * 100:.0f}%)"
            slouch_state = "ALERT" if self.slouch.active else "ok"
        face = "n/a"
        if self.close.raw is not None and self.close.value is not None:
            face = f"{self.close.raw:.2f}x (avg {self.close.value:.2f}x)"
        close_state = "ALERT" if self.close.active else "ok"
        return (
            f"[{t:6.1f}s] neck {neck} | face {face} | "
            f"slouch {slouch_state} | too_close {close_state}"
        )


def describe(event: Event) -> str:
    verb = "RAISED " if event.active else "CLEARED"
    if event.value is None or event.raw is None:
        detail = "tracking lost"
    elif event.detector == "slouch":
        detail = f"neck now {event.raw * 100:.0f}%, average {event.value * 100:.0f}% of baseline"
    else:
        detail = f"face now {event.raw:.2f}x, average {event.value:.2f}x baseline size"
    return f"{verb} {event.detector:<9} ({detail})"
