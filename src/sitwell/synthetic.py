"""Deterministic synthetic landmark sequences for tests. They contain no real faces."""

from __future__ import annotations

import math

import numpy as np

from sitwell.keypoints import KEYPOINTS, N_KEYPOINTS, Observation

# good: upright. slouch: head forward, down and closer, shoulders up. lean_in: only closer to the
# screen. hunch: only head down and shoulders up. absent: nobody there. episode: a timeline.
KINDS = ("good", "slouch", "absent", "lean_in", "hunch", "episode", "blinks")
FIXTURE_KINDS = ("good", "slouch", "absent", "episode")  # the ones committed under tests/fixtures
DEFAULT_SECONDS = {"episode": 65.0}  # every other kind defaults to 30 s
DEFAULT_FPS = {"blinks": 12.0}  # every other kind defaults to 4 fps
BLINK_TIMES = tuple(1.5 + 3.0 * i for i in range(10))  # the 10 blinks of the "blinks" kind
_BLINK_SECONDS = 0.17

# The episode: a 2 s glitch early on (must raise nothing), then a sustained slouch, then recovery.
_EPISODE = (("good", 10.0), ("slouch", 2.0), ("good", 8.0), ("slouch", 30.0), ("good", 15.0))

# Geometry in normalized image coordinates (x right, y down), facing the camera.
_EYE_WIDTH = 0.038
_EYE_OPEN_RATIO = 0.30  # eye aspect ratio of an open eye

# Posture presets: (face scale, head drop, shoulder rise, shoulder spread), relative to upright.
# A bigger face means the head moved toward the screen; a drop moves it down in the image.
_PRESETS = {
    "slouch": (1.25, 0.07, -0.03, 1.08),
    "lean_in": (1.30, 0.0, 0.0, 1.0),
    "hunch": (1.0, 0.08, -0.03, 1.0),
}


def _eye(outer_x: float, centre_y: float, direction: int) -> list[tuple[float, float, float]]:
    """Six eye points: outer, upper-outer, upper-inner, inner, lower-inner, lower-outer."""
    gap = _EYE_OPEN_RATIO * _EYE_WIDTH / 2
    across = (0.0, 0.25, 0.75, 1.0, 0.75, 0.25)
    up_down = (0.0, -gap, -gap, 0.0, gap, gap)
    return [
        (outer_x + direction * _EYE_WIDTH * a, centre_y + v, 0.0)
        for a, v in zip(across, up_down, strict=True)
    ]


def _upright() -> dict[str, tuple[float, float, float]]:
    points = {
        "nose_tip": (0.500, 0.440, -0.060),
        "chin": (0.500, 0.560, -0.030),
        "forehead": (0.500, 0.300, -0.020),
        "cheek_right": (0.430, 0.440, 0.020),
        "cheek_left": (0.570, 0.440, 0.020),
        "ear_right": (0.415, 0.420, 0.000),
        "ear_left": (0.585, 0.420, 0.000),
        "shoulder_right": (0.300, 0.780, 0.000),
        "shoulder_left": (0.700, 0.780, 0.000),
    }
    for i, p in enumerate(_eye(0.447, 0.390, +1), start=1):
        points[f"eye_right_{i}"] = p
    for i, p in enumerate(_eye(0.553, 0.390, -1), start=1):
        points[f"eye_left_{i}"] = p
    return points


def _posture(
    upright: dict[str, tuple[float, float, float]],
    head_scale: float,
    head_drop: float,
    shoulder_rise: float,
    shoulder_spread: float,
):
    out = {}
    cx, cy = 0.5, 0.45
    for name, (x, y, z) in upright.items():
        if name.startswith("shoulder"):
            out[name] = (0.5 + (x - 0.5) * shoulder_spread, y + shoulder_rise, z)
        else:
            out[name] = (
                cx + (x - cx) * head_scale,
                cy + (y - cy) * head_scale + head_drop,
                z * head_scale,
            )
    return out


def _base_for(kind: str) -> dict[str, tuple[float, float, float]]:
    if kind == "good":
        return _upright()
    return _posture(_upright(), *_PRESETS[kind])


def _kind_at(kind: str, t: float) -> str:
    """The posture shown at time t: the kind itself, or the scheduled one for an episode."""
    if kind != "episode":
        return kind
    elapsed = 0.0
    for segment_kind, length in _EPISODE:
        elapsed += length
        if t < elapsed:
            return segment_kind
    return _EPISODE[-1][0]


def _jitter(t: float, group: int, axis: int) -> float:
    """Tiny deterministic sway so frames are not identical (no random numbers involved).

    The head points share one sway and the shoulders another, so shapes such as the eyes
    stay rigid and measurements like the eye aspect ratio stay exact.
    """
    phase = 1.7 * group + 0.9 * axis
    slow = 0.0015 * math.sin(2 * math.pi * 0.25 * t + phase)
    fast = 0.0005 * math.sin(2 * math.pi * 0.9 * t + 2.3 * phase)
    return slow + fast


def generate(
    kind: str, seconds: float | None = None, fps: float | None = None
) -> list[Observation]:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; choose from {', '.join(KINDS)}")
    if seconds is None:
        seconds = DEFAULT_SECONDS.get(kind, 30.0)
    if fps is None:
        fps = DEFAULT_FPS.get(kind, 4.0)
    bases = {name: _base_for(name) for name in ("good", *_PRESETS)}
    frames = []
    for i in range(int(round(seconds * fps))):
        t = i / fps
        current = _kind_at(kind, t)
        closed = current == "blinks" and any(0 <= t - b < _BLINK_SECONDS for b in BLINK_TIMES)
        if current == "blinks":
            current = "good"
        if current == "absent":
            points = np.full((N_KEYPOINTS, 3), np.nan, dtype=np.float32)
        else:
            pts = np.array([bases[current][name] for name in KEYPOINTS], dtype=np.float64)
            for k, name in enumerate(KEYPOINTS):
                if closed and name.startswith("eye_"):
                    pts[k, 1] = 0.390 + (pts[k, 1] - 0.390) * 0.1  # lids meet
                group = 1 if name.startswith("shoulder") else 0
                pts[k, 0] += _jitter(t, group, 0)
                pts[k, 1] += _jitter(t, group, 1)
            points = pts.astype(np.float32)
        frames.append(Observation(t, points))
    return frames
