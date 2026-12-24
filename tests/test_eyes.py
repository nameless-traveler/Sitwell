import pytest

from sitwell import synthetic
from sitwell.config import BlinkConfig
from sitwell.eyes import BlinkTracker, eye_ratio, head_turn, sampling_rate
from sitwell.keypoints import Observation
from timeline import timeline, turned_away


def track(frames, **overrides):
    tracker = BlinkTracker(BlinkConfig(**overrides), turned_away=0.2)
    events = [event for f in frames if (event := tracker.update(f)) is not None]
    return tracker, events


def test_eye_ratio_tells_open_from_closed():
    frames = synthetic.generate("blinks")
    ratios = [eye_ratio(f) for f in frames]
    assert max(ratios) == pytest.approx(0.30, abs=0.01)
    assert min(ratios) < 0.05


def test_nothing_is_measured_without_a_face():
    absent = synthetic.generate("absent", 1)[0]
    assert eye_ratio(absent) is None and head_turn(absent) is None


def test_head_turn_is_zero_facing_the_camera_and_large_when_turned():
    good = synthetic.generate("good", 1)
    assert head_turn(good[0]) == pytest.approx(0.0, abs=0.01)
    assert abs(head_turn(turned_away(good)[0])) > 0.2


def test_counts_the_known_number_of_blinks():
    tracker, _ = track(synthetic.generate("blinks"))
    assert tracker.count == len(synthetic.BLINK_TIMES) == 10
    assert tracker.watched_seconds == pytest.approx(30.0, abs=0.2)


def test_counting_holds_up_at_a_lower_frame_rate():
    tracker, _ = track(synthetic.generate("blinks", fps=8.0))
    assert abs(tracker.count - 10) <= 1


def test_slow_frames_are_not_trusted_for_blinks():
    tracker, events = track(synthetic.generate("blinks", fps=4.0))
    assert tracker.watched_seconds == 0 and tracker.count == 0 and events == []


def test_a_long_closure_is_not_a_blink():
    frames = synthetic.generate("blinks")
    closed = min(frames, key=eye_ratio).points
    held = [Observation(f.t, closed) if 10.0 <= f.t < 12.0 else f for f in frames]
    tracker, _ = track(held)
    assert tracker.count == 9  # the blink inside those 2 s is swallowed, nothing is added


def test_frames_with_the_head_turned_are_ignored():
    tracker, _ = track(turned_away(synthetic.generate("blinks")))
    assert tracker.count == 0 and tracker.watched_seconds == 0


def test_a_normal_blink_rate_raises_nothing():
    tracker, events = track(timeline(("blinks", 30), ("blinks", 30), fps=12.0))
    assert events == [] and tracker.rate == pytest.approx(20, abs=1)


def test_a_low_rate_raises_once_and_clears_when_blinking_returns():
    frames = timeline(("good", 40), ("blinks", 30), ("blinks", 30), fps=12.0)
    tracker, events = track(frames)
    assert [event.active for event in events] == [True, False]
    assert events[0].t == pytest.approx(25.0, abs=0.5)  # after 25 s of watching with no blink
    assert not tracker.active


def test_old_samples_drop_out_of_the_rate():
    frames = timeline(("good", 40), ("blinks", 30), fps=12.0)
    tracker, _ = track(frames, blink_history_seconds=200.0, sample_seconds=30.0)
    later = timeline(("blinks", 30), ("blinks", 30), fps=12.0)
    for i, f in enumerate(later):
        tracker.update(Observation(500.0 + f.t, f.points))
        if i == 100:  # the old samples have expired and there are not enough new ones yet
            assert tracker.rate is None
    assert tracker.rate == pytest.approx(20, abs=2)  # only the recent stretch counts


def test_sampling_runs_fast_only_at_the_end_of_each_period():
    rate = sampling_rate(2.0, BlinkConfig())
    assert [rate(t) for t in (0, 49.9, 50, 59.9, 60, 110)] == [2, 2, 12, 12, 2, 12]


def test_with_the_real_sampling_schedule_a_rate_appears_after_about_three_minutes():
    """Drive the tracker with the frame times `watch` really produces (no real waiting)."""
    config = BlinkConfig()
    rate = sampling_rate(2.0, config)
    open_eyes = synthetic.generate("good", 1)[0].points
    tracker, t = BlinkTracker(config, turned_away=0.2), 0.0
    while tracker.rate is None and t < 600:
        tracker.update(Observation(t, open_eyes))
        t += 1.0 / rate(t)
    assert 175 <= t <= 185  # the third 10 s sample ends at 180 s
