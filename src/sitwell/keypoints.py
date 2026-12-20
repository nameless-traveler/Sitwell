"""The keypoints Sitwell tracks, and the observation type every other module shares.

Only a few named points are kept, not the full 478-point face mesh: enough for posture,
distance and blink detection, too little to reconstruct a face. "left" and "right" are the
subject's own, as in MediaPipe. Sitwell never mirrors the camera image.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Indices into MediaPipe's 478-point face mesh. Eye points run: outer corner, upper-outer,
# upper-inner, inner corner, lower-inner, lower-outer (the order the eye aspect ratio uses).
FACE_INDEX: dict[str, int] = {
    "nose_tip": 1,
    "chin": 152,
    "forehead": 10,
    "cheek_right": 234,
    "cheek_left": 454,
    "eye_right_1": 33,
    "eye_right_2": 160,
    "eye_right_3": 158,
    "eye_right_4": 133,
    "eye_right_5": 153,
    "eye_right_6": 144,
    "eye_left_1": 263,
    "eye_left_2": 387,
    "eye_left_3": 385,
    "eye_left_4": 362,
    "eye_left_5": 380,
    "eye_left_6": 373,
}

# Indices into MediaPipe's 33-point pose model (tests check these against its enum).
POSE_INDEX: dict[str, int] = {
    "ear_left": 7,
    "ear_right": 8,
    "shoulder_left": 11,
    "shoulder_right": 12,
}

KEYPOINTS: tuple[str, ...] = (*FACE_INDEX, *POSE_INDEX)
N_FACE = len(FACE_INDEX)
N_KEYPOINTS = len(KEYPOINTS)


@dataclass(frozen=True, eq=False)
class Observation:
    """One processed frame: when it happened and where each keypoint was.

    `points` has shape (N_KEYPOINTS, 3): normalized image x, y and a relative depth z.
    A keypoint that was not detected is NaN.
    """

    t: float
    points: np.ndarray

    def __post_init__(self) -> None:
        if self.points.shape != (N_KEYPOINTS, 3):
            raise ValueError(f"points must have shape ({N_KEYPOINTS}, 3), got {self.points.shape}")

    @property
    def face_found(self) -> bool:
        return not np.isnan(self.points[:N_FACE, 0]).any()

    @property
    def pose_found(self) -> bool:
        return not np.isnan(self.points[N_FACE:, 0]).any()

    @property
    def present(self) -> bool:
        return self.face_found or self.pose_found

    def point(self, name: str) -> np.ndarray:
        return self.points[KEYPOINTS.index(name)]
