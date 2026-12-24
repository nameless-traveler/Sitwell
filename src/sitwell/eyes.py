"""Eyes: how open they are, where the head points, blink counting and when to sample fast.

A blink lasts 0.1 to 0.4 s, so it is only counted while frames arrive quickly. Running fast all
the time costs too much CPU, so Sitwell samples in short bursts and estimates a rate from them.
"""

from __future__ import annotations

import statistics
from collections import deque
from collections.abc import Callable

import numpy as np

from sitwell.config import BlinkConfig
from sitwell.events import Event
from sitwell.keypoints import Observation

MAX_SAMPLE_GAP = 0.15  # seconds: frames further apart than this cannot be trusted to show blinks


def eye_ratio(obs: Observation) -> float | None:
    """Mean eye aspect ratio (eyelid gap over eye width). Small means closed."""
    if not obs.face_found:
        return None
    ratios = []
    for side in ("left", "right"):
        p = [obs.point(f"eye_{side}_{i}")[:2] for i in range(1, 7)]
        width = float(np.linalg.norm(p[0] - p[3]))
        if width < 1e-6:
            return None
        gap = float(np.linalg.norm(p[1] - p[5]) + np.linalg.norm(p[2] - p[4]))
        ratios.append(gap / (2 * width))
    return sum(ratios) / 2


def head_turn(obs: Observation) -> float | None:
    """0 when facing the camera; towards -0.5 or +0.5 as the head turns to a side."""
    if not obs.face_found:
        return None
    right = float(obs.point("cheek_right")[0])
    span = float(obs.point("cheek_left")[0]) - right
    if abs(span) < 1e-6:
        return None
    return (float(obs.point("nose_tip")[0]) - right) / span - 0.5


def is_looking(obs: Observation, turned_away: float) -> bool:
    turn = head_turn(obs)
    return turn is not None and abs(turn) <= turned_away


def sampling_rate(base_fps: float, config: BlinkConfig) -> Callable[[float], float]:
    """Frames per second at time t: `base_fps`, with a fast burst at the end of each period."""

    def rate(t: float) -> float:
        start = config.sample_every_seconds - config.sample_seconds
        return config.blink_fps if t % config.sample_every_seconds >= start else base_fps

    return rate


class BlinkTracker:
    """Counts blinks in fast stretches and raises an event when the rate stays low."""

    def __init__(
        self, config: BlinkConfig, turned_away: float, open_ratio_baseline: float | None = None
    ) -> None:
        self._cfg = config
        self._turned_away = turned_away
        self._baseline = open_ratio_baseline
        self._recent: deque[float] = deque(maxlen=300)  # for a reference without a baseline
        self._samples: deque[tuple[float, float, int]] = deque()  # (t, seconds, blinks)
        self.count = 0
        self.watched_seconds = 0.0
        self.rate: float | None = None  # blinks per minute over the recent history
        self.active = False
        self._break_stream()

    def _break_stream(self) -> None:
        self._last_t: float | None = None
        self._closed_since: float | None = None
        self._ready = False  # open eyes seen, so the next closing can be a blink

    def update(self, obs: Observation) -> Event | None:
        cfg = self._cfg
        ratio = eye_ratio(obs)
        if ratio is None or not is_looking(obs, self._turned_away):
            self._break_stream()
            return None
        self._recent.append(ratio)
        reference = self._baseline or statistics.median(self._recent)
        dt = None if self._last_t is None else obs.t - self._last_t
        self._last_t = obs.t
        if dt is None or dt > MAX_SAMPLE_GAP:
            self._closed_since = None
            self._ready = ratio > cfg.open_ratio * reference
            return None
        blinked = 0
        if ratio < cfg.closed_ratio * reference:
            if self._ready and self._closed_since is None:
                self._closed_since = obs.t
        elif ratio > cfg.open_ratio * reference:
            if self._closed_since is not None:
                blinked = int(obs.t - self._closed_since <= cfg.max_blink_seconds)
            self._closed_since = None
            self._ready = True
        if self._closed_since is not None and obs.t - self._closed_since > cfg.max_blink_seconds:
            self._closed_since, self._ready = None, False  # looking down or resting, not a blink
        self.count += blinked
        self.watched_seconds += dt
        self._samples.append((obs.t, dt, blinked))
        return self._judge(obs.t)

    def _judge(self, t: float) -> Event | None:
        cfg = self._cfg
        while self._samples and self._samples[0][0] < t - cfg.blink_history_seconds:
            self._samples.popleft()
        seconds = sum(sample[1] for sample in self._samples)
        if seconds < cfg.blink_min_seconds:
            self.rate = None  # never show a figure that old data no longer supports
            return None
        self.rate = 60 * sum(sample[2] for sample in self._samples) / seconds
        if not self.active and self.rate < cfg.low_blinks_per_minute:
            self.active = True
            return Event("blink_rate", t, True, self.rate)
        if self.active and self.rate >= cfg.ok_blinks_per_minute:
            self.active = False
            return Event("blink_rate", t, False, self.rate)
        return None
