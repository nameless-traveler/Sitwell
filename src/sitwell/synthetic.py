"""Deterministic synthetic landmark sequences for tests. They contain no real faces."""

from __future__ import annotations

import math

import numpy as np

from sitwell.keypoints import KEYPOINTS, N_KEYPOINTS, Observation

KINDS = ("good", "slouch", "absent")

# Geometry in normalized image coordinates (x right, y down), facing the camera.
_EYE_WIDTH = 0.038
_EYE_OPEN_RATIO = 0.30  # eye aspect ratio of an open eye

_SLOUCH_HEAD_SCALE = 1.25  # the face looks bigger: the head moved toward the screen
_SLOUCH_HEAD_DROP = 0.07  # and down
_SLOUCH_SHOULDER_RISE = -0.03
_SLOUCH_SHOULDER_SPREAD = 1.08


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


def _slouched(upright: dict[str, tuple[float, float, float]]):
    out = {}
    cx, cy = 0.5, 0.45
    for name, (x, y, z) in upright.items():
        if name.startswith("shoulder"):
            out[name] = (
                0.5 + (x - 0.5) * _SLOUCH_SHOULDER_SPREAD,
                y + _SLOUCH_SHOULDER_RISE,
                z,
            )
        else:
            out[name] = (
                cx + (x - cx) * _SLOUCH_HEAD_SCALE,
                cy + (y - cy) * _SLOUCH_HEAD_SCALE + _SLOUCH_HEAD_DROP,
                z * _SLOUCH_HEAD_SCALE,
            )
    return out


def _jitter(t: float, group: int, axis: int) -> float:
    """Tiny deterministic sway so frames are not identical (no random numbers involved).

    The head points share one sway and the shoulders another, so shapes such as the eyes
    stay rigid and measurements like the eye aspect ratio stay exact.
    """
    phase = 1.7 * group + 0.9 * axis
    slow = 0.0015 * math.sin(2 * math.pi * 0.25 * t + phase)
    fast = 0.0005 * math.sin(2 * math.pi * 0.9 * t + 2.3 * phase)
    return slow + fast


def generate(kind: str, seconds: float = 30.0, fps: float = 4.0) -> list[Observation]:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; choose from {', '.join(KINDS)}")
    base = _upright() if kind == "good" else _slouched(_upright())
    frames = []
    for i in range(int(round(seconds * fps))):
        t = i / fps
        if kind == "absent":
            points = np.full((N_KEYPOINTS, 3), np.nan, dtype=np.float32)
        else:
            pts = np.array([base[name] for name in KEYPOINTS], dtype=np.float64)
            for k, name in enumerate(KEYPOINTS):
                group = 1 if name.startswith("shoulder") else 0
                pts[k, 0] += _jitter(t, group, 0)
                pts[k, 1] += _jitter(t, group, 1)
            points = pts.astype(np.float32)
        frames.append(Observation(t, points))
    return frames
