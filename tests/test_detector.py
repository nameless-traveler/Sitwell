from types import SimpleNamespace

import numpy as np
import pytest

from sitwell.detector import MediaPipeDetector, points_from_results
from sitwell.keypoints import FACE_INDEX, KEYPOINTS, POSE_INDEX
from sitwell.resources import StageTimer


def landmark(x, y, z):
    return SimpleNamespace(x=x, y=y, z=z)


FACE = [landmark(i / 1000, i / 2000, 0.1) for i in range(478)]
POSE = [landmark(i / 100, i / 200, -0.1) for i in range(33)]


def test_picks_the_named_keypoints_out_of_both_results():
    points = points_from_results(
        SimpleNamespace(face_landmarks=[FACE]), SimpleNamespace(pose_landmarks=[POSE])
    )
    chin = points[KEYPOINTS.index("chin")]
    assert chin == pytest.approx([FACE_INDEX["chin"] / 1000, FACE_INDEX["chin"] / 2000, 0.1])
    shoulder = points[KEYPOINTS.index("shoulder_left")]
    assert shoulder == pytest.approx(
        [POSE_INDEX["shoulder_left"] / 100, POSE_INDEX["shoulder_left"] / 200, -0.1]
    )
    assert not np.isnan(points).any()


def test_no_face_detected_leaves_face_points_nan_but_keeps_pose():
    points = points_from_results(
        SimpleNamespace(face_landmarks=[]), SimpleNamespace(pose_landmarks=[POSE])
    )
    assert np.isnan(points[KEYPOINTS.index("nose_tip")]).all()
    assert not np.isnan(points[KEYPOINTS.index("ear_left")]).any()


def test_pose_disabled_leaves_pose_points_nan():
    points = points_from_results(SimpleNamespace(face_landmarks=[FACE]), None)
    assert not np.isnan(points[KEYPOINTS.index("nose_tip")]).any()
    assert np.isnan(points[KEYPOINTS.index("shoulder_right")]).all()


def test_nobody_in_frame_gives_all_nan():
    points = points_from_results(
        SimpleNamespace(face_landmarks=[]), SimpleNamespace(pose_landmarks=[])
    )
    assert np.isnan(points).all()


# --- the detector's pose scheduling, with stand-ins for MediaPipe ---


class FakeLandmarker:
    def __init__(self, make_result):
        self.calls = []
        self.closed = False
        self._make_result = make_result

    def detect_for_video(self, image, timestamp_ms):
        self.calls.append(timestamp_ms)
        return self._make_result(len(self.calls))

    def close(self):
        self.closed = True


FAKE_MP = SimpleNamespace(
    ImageFormat=SimpleNamespace(SRGB="srgb"),
    Image=lambda image_format, data: SimpleNamespace(format=image_format, data=data),
)


def pose_result_for_call(n):
    # z tells us which pose call produced these landmarks
    return SimpleNamespace(pose_landmarks=[[landmark(i / 100, i / 200, n / 10) for i in range(33)]])


def make_detector(pose_every, timer=None):
    face = FakeLandmarker(lambda n: SimpleNamespace(face_landmarks=[FACE]))
    pose = FakeLandmarker(pose_result_for_call)
    return MediaPipeDetector(face, pose, FAKE_MP, pose_every, timer), face, pose


def test_pose_runs_every_nth_frame_and_is_reused_in_between():
    detector, face, pose = make_detector(pose_every=3)
    frame = np.zeros((4, 4, 3), np.uint8)
    shoulder = KEYPOINTS.index("shoulder_left")
    z_per_frame = [detector.detect(frame, i * 250)[shoulder][2] for i in range(7)]
    assert len(face.calls) == 7  # the face is tracked on every frame
    assert len(pose.calls) == 3  # frames 0, 3 and 6 only
    assert z_per_frame == pytest.approx([0.1, 0.1, 0.1, 0.2, 0.2, 0.2, 0.3])


def test_pose_every_one_runs_pose_on_every_frame():
    detector, _, pose = make_detector(pose_every=1)
    frame = np.zeros((4, 4, 3), np.uint8)
    for i in range(4):
        detector.detect(frame, i)
    assert len(pose.calls) == 4


def test_pose_every_must_be_positive():
    with pytest.raises(ValueError):
        make_detector(pose_every=0)


def test_detector_without_pose_leaves_pose_points_nan():
    face = FakeLandmarker(lambda n: SimpleNamespace(face_landmarks=[FACE]))
    detector = MediaPipeDetector(face, None, FAKE_MP)
    points = detector.detect(np.zeros((4, 4, 3), np.uint8), 0)
    assert np.isnan(points[KEYPOINTS.index("shoulder_left")]).all()


def test_detector_reports_its_stages_to_the_timer():
    detector, _, _ = make_detector(pose_every=1, timer=StageTimer())
    detector.detect(np.zeros((4, 4, 3), np.uint8), 0)
    stages = set(detector._timer.breakdown_ms(1, 1.0)) - {"other", "total"}
    assert stages == {"flip", "image", "face", "pose"}


def test_close_closes_both_landmarkers():
    detector, face, pose = make_detector(pose_every=1)
    detector.close()
    detector.close()  # safe to call twice
    assert face.closed and pose.closed
