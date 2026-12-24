import itertools
from pathlib import Path

import numpy as np
import pytest

from sitwell import recording
from sitwell.keypoints import N_KEYPOINTS
from sitwell.sources import CameraError, CameraSource, ReplaySource

FIXTURES = Path(__file__).parent / "fixtures"


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeCapture:
    def __init__(self, opened=True, frames_ok=True):
        self.opened = opened
        self.frames_ok = frames_ok
        self.reads = 0
        self.releases = 0

    def isOpened(self):  # noqa: N802 - mirrors OpenCV's method name
        return self.opened

    def read(self):
        self.reads += 1
        return self.frames_ok, (np.zeros((4, 4, 3), np.uint8) if self.frames_ok else None)

    def release(self):
        self.releases += 1


class FakeDetector:
    def __init__(self, clock=None, cost=0.0):
        self.timestamps = []
        self.closed = False
        self._clock = clock
        self._cost = cost

    def detect(self, frame, timestamp_ms):
        self.timestamps.append(timestamp_ms)
        if self._clock is not None:
            self._clock.now += self._cost
        return np.zeros((N_KEYPOINTS, 3), np.float32)

    def close(self):
        self.closed = True


def make_source(clock, captures, detector=None, **kwargs):
    detector = detector or FakeDetector()
    source = CameraSource(
        detector,
        capture_factory=lambda device: captures.pop(0),
        clock=clock,
        sleep=clock.sleep,
        **kwargs,
    )
    return source, detector


def test_frames_arrive_at_the_capped_rate():
    clock = FakeClock()
    source, detector = make_source(clock, [FakeCapture()], fps=4.0)
    frames = list(itertools.islice(source, 5))
    assert [f.t for f in frames] == pytest.approx([0.0, 0.25, 0.5, 0.75, 1.0])
    assert detector.timestamps == [0, 250, 500, 750, 1000]
    assert sum(clock.sleeps) == pytest.approx(1.0)


def test_slow_processing_does_not_cause_a_catch_up_burst():
    clock = FakeClock()
    detector = FakeDetector(clock, cost=0.5)  # each frame takes twice the 0.25 s interval
    source, _ = make_source(clock, [FakeCapture()], detector=detector, fps=4.0)
    frames = list(itertools.islice(source, 3))
    assert [f.t for f in frames] == pytest.approx([0.0, 0.5, 1.0])
    assert clock.sleeps == []


def test_pause_releases_the_camera_and_resume_reopens_it():
    clock = FakeClock()
    first, second = FakeCapture(), FakeCapture()
    source, detector = make_source(clock, [first, second])
    frames = iter(source)
    next(frames)
    next(frames)
    source.pause()
    assert first.releases == 1
    source.resume()
    next(frames)
    assert second.reads == 1
    source.close()
    assert second.releases == 1
    assert detector.closed


def test_close_ends_iteration_and_releases_everything():
    clock = FakeClock()
    capture = FakeCapture()
    source, detector = make_source(clock, [capture])
    frames = iter(source)
    next(frames)
    source.close()
    with pytest.raises(StopIteration):
        next(frames)
    assert capture.releases == 1
    assert detector.closed


def test_context_manager_releases_the_camera_on_error():
    clock = FakeClock()
    capture = FakeCapture()
    source, detector = make_source(clock, [capture])
    with pytest.raises(RuntimeError), source:
        raise RuntimeError("boom")
    assert capture.releases == 1
    assert detector.closed


def test_unopenable_camera_raises_a_clear_error():
    clock = FakeClock()
    capture = FakeCapture(opened=False)
    source, _ = make_source(clock, [capture])
    with pytest.raises(CameraError, match="/dev/video0"):
        source.open()
    assert capture.releases == 1


def test_camera_that_stops_delivering_frames_raises():
    clock = FakeClock()
    capture = FakeCapture(frames_ok=False)
    source, _ = make_source(clock, [capture], max_read_failures=3)
    with pytest.raises(CameraError, match="stopped delivering"):
        list(source)
    assert capture.reads == 3


def test_fps_must_be_positive():
    with pytest.raises(ValueError):
        CameraSource(FakeDetector(), fps=0)


def test_replaying_a_fixture_twice_gives_identical_output():
    source = ReplaySource(FIXTURES / "slouch.jsonl")
    first = recording.observation_digest(source)
    second = recording.observation_digest(source)
    assert first == second
    assert first == recording.observation_digest(ReplaySource(FIXTURES / "slouch.jsonl"))


def test_real_opencv_path_reports_a_missing_device_cleanly():
    source = CameraSource(FakeDetector(), device="/dev/sitwell-no-such-camera")
    with pytest.raises(CameraError, match="sitwell-no-such-camera"):
        source.open()


def test_camera_reads_are_reported_to_the_timer():
    from sitwell.resources import StageTimer

    clock = FakeClock()
    ticks = itertools.count(0, 2)  # each timed stage appears to take 2 s of CPU
    timer = StageTimer(cpu_time=lambda: float(next(ticks)))
    source, _ = make_source(clock, [FakeCapture()], timer=timer)
    list(itertools.islice(source, 3))
    assert source.timer is timer
    assert timer.breakdown_ms(frames=3, total_cpu_seconds=30)["capture"] == pytest.approx(2000.0)


def test_the_frame_rate_can_change_over_time():
    clock = FakeClock()
    source, _ = make_source(clock, [FakeCapture()], rate=lambda t: 2.0 if t < 1.0 else 10.0)
    frames = list(itertools.islice(source, 6))
    assert [f.t for f in frames] == pytest.approx([0.0, 0.5, 1.0, 1.5, 1.6, 1.7])
