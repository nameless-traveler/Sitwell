"""MediaPipe wrapper: turns camera frames into Sitwell keypoints."""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from sitwell.keypoints import FACE_INDEX, KEYPOINTS, N_KEYPOINTS, POSE_INDEX
from sitwell.models import FACE_MODEL, POSE_MODEL
from sitwell.resources import StageTimer

_FACE_SLOTS = [(KEYPOINTS.index(name), index) for name, index in FACE_INDEX.items()]
_POSE_SLOTS = [(KEYPOINTS.index(name), index) for name, index in POSE_INDEX.items()]


def _first(landmark_lists):
    """The first detected person's landmarks, or None when nobody was detected."""
    return landmark_lists[0] if landmark_lists else None


def points_from_results(face_result, pose_result) -> np.ndarray:
    """Pick Sitwell's keypoints out of MediaPipe results. Undetected points are NaN."""
    points = np.full((N_KEYPOINTS, 3), np.nan, dtype=np.float32)
    face = _first(face_result.face_landmarks) if face_result is not None else None
    if face is not None:
        for slot, index in _FACE_SLOTS:
            landmark = face[index]
            points[slot] = (landmark.x, landmark.y, landmark.z)
    pose = _first(pose_result.pose_landmarks) if pose_result is not None else None
    if pose is not None:
        for slot, index in _POSE_SLOTS:
            landmark = pose[index]
            points[slot] = (landmark.x, landmark.y, landmark.z)
    return points


class MediaPipeDetector:
    """Face (and optionally pose) landmarks from BGR camera frames, in video mode.

    The pose model can run on every Nth frame only (`pose_every`); in between, the last pose
    result is reused. Shoulders move slowly, so this saves CPU at little cost.
    """

    def __init__(
        self,
        face: Any,
        pose: Any | None,
        mp: Any,
        pose_every: int = 1,
        timer: StageTimer | None = None,
    ) -> None:
        if pose_every < 1:
            raise ValueError("pose_every must be at least 1")
        self._face = face
        self._pose = pose
        self._mp = mp
        self._pose_every = pose_every
        self._timer = timer
        self._frame = 0
        self._last_pose_result: Any = None

    @classmethod
    def from_models(
        cls,
        models_dir: Path,
        use_pose: bool = True,
        pose_every: int = 1,
        timer: StageTimer | None = None,
    ) -> MediaPipeDetector:
        import mediapipe as mp  # imported here so replaying files stays light

        tasks = mp.tasks
        vision = tasks.vision
        face = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=tasks.BaseOptions(
                    model_asset_path=str(models_dir / FACE_MODEL.filename)
                ),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
            )
        )
        pose = None
        if use_pose:
            pose = vision.PoseLandmarker.create_from_options(
                vision.PoseLandmarkerOptions(
                    base_options=tasks.BaseOptions(
                        model_asset_path=str(models_dir / POSE_MODEL.filename)
                    ),
                    running_mode=vision.RunningMode.VIDEO,
                    num_poses=1,
                )
            )
        return cls(face, pose, mp, pose_every, timer)

    def _stage(self, name: str):
        return self._timer.stage(name) if self._timer else nullcontext()

    def detect(self, frame_bgr: np.ndarray, timestamp_ms: int) -> np.ndarray:
        with self._stage("flip"):
            rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        with self._stage("image"):
            image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        with self._stage("face"):
            face_result = self._face.detect_for_video(image, timestamp_ms)
        if self._pose is not None and self._frame % self._pose_every == 0:
            with self._stage("pose"):
                self._last_pose_result = self._pose.detect_for_video(image, timestamp_ms)
        self._frame += 1
        pose_result = self._last_pose_result if self._pose is not None else None
        return points_from_results(face_result, pose_result)

    def close(self) -> None:
        if self._face is not None:
            self._face.close()
            self._face = None
        if self._pose is not None:
            self._pose.close()
            self._pose = None
