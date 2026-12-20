import numpy as np
import pytest
from mediapipe.tasks.python import vision

from sitwell import keypoints as kp


def _vertices(group):
    return {v for connection in group for v in (connection.start, connection.end)}


def test_keypoint_names_are_unique():
    assert len(set(kp.KEYPOINTS)) == len(kp.KEYPOINTS) == kp.N_KEYPOINTS


def test_eye_points_belong_to_the_matching_mediapipe_eye():
    groups = vision.FaceLandmarksConnections
    left = _vertices(groups.FACE_LANDMARKS_LEFT_EYE)
    right = _vertices(groups.FACE_LANDMARKS_RIGHT_EYE)
    for i in range(1, 7):
        assert kp.FACE_INDEX[f"eye_left_{i}"] in left
        assert kp.FACE_INDEX[f"eye_right_{i}"] in right


def test_face_outline_and_nose_points_match_mediapipe():
    groups = vision.FaceLandmarksConnections
    oval = _vertices(groups.FACE_LANDMARKS_FACE_OVAL)
    for name in ("forehead", "chin", "cheek_right", "cheek_left"):
        assert kp.FACE_INDEX[name] in oval
    assert kp.FACE_INDEX["nose_tip"] in _vertices(groups.FACE_LANDMARKS_NOSE)


def test_pose_indices_match_mediapipe_enum():
    pose = vision.PoseLandmark
    assert kp.POSE_INDEX["ear_left"] == pose.LEFT_EAR.value
    assert kp.POSE_INDEX["ear_right"] == pose.RIGHT_EAR.value
    assert kp.POSE_INDEX["shoulder_left"] == pose.LEFT_SHOULDER.value
    assert kp.POSE_INDEX["shoulder_right"] == pose.RIGHT_SHOULDER.value


def test_observation_rejects_wrong_shape():
    with pytest.raises(ValueError):
        kp.Observation(0.0, np.zeros((3, 3), dtype=np.float32))


def test_observation_presence_flags():
    points = np.full((kp.N_KEYPOINTS, 3), np.nan, dtype=np.float32)
    assert not kp.Observation(0.0, points).present
    points[: kp.N_FACE] = 0.5
    obs = kp.Observation(0.0, points)
    assert obs.face_found and not obs.pose_found and obs.present
    points[kp.N_FACE :] = 0.5
    assert kp.Observation(0.0, points).pose_found
