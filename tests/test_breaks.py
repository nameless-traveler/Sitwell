import pytest

from sitwell.breaks import BreakTimer
from sitwell.config import BreakConfig
from sitwell.keypoints import Observation
from timeline import timeline

ONE_MINUTE = BreakConfig(break_every_minutes=1.0, break_away_seconds=20.0)


def run(frames):
    timer = BreakTimer(ONE_MINUTE)
    events = [event for f in frames if (event := timer.update(f)) is not None]
    return timer, events


def test_a_break_becomes_due_once_after_the_screen_time():
    timer, events = run(timeline(("good", 150)))
    assert [e.active for e in events] == [True]
    assert events[0].t == pytest.approx(60.0, abs=0.5)
    assert timer.due


@pytest.mark.parametrize("away", ["absent", "turned"])
def test_being_away_pauses_the_timer(away):
    _, events = run(timeline(("good", 30), (away, 10), ("good", 40)))
    assert events[0].t == pytest.approx(71.5, abs=2.0)  # 10 s away did not count


@pytest.mark.parametrize("away", ["absent", "turned"])
def test_twenty_seconds_away_restarts_the_timer(away):
    timer, events = run(timeline(("good", 50), (away, 25), ("good", 50)))
    assert events == []
    assert timer.screen_seconds == pytest.approx(50.0, abs=2.0)


def test_a_glance_back_does_not_spoil_a_break():
    timer, _ = run(timeline(("good", 50), ("absent", 12), ("good", 1), ("absent", 12)))
    assert timer.screen_seconds == 0


def test_taking_a_due_break_is_reported():
    timer, events = run(timeline(("good", 70), ("absent", 25), ("good", 5)))
    assert [e.active for e in events] == [True, False]
    assert not timer.due
    assert timer.remaining_seconds == pytest.approx(55.0, abs=2.0)


def test_a_long_gap_without_frames_counts_as_being_away():
    frames = timeline(("good", 50))
    later = [Observation(200.0 + f.t, f.points) for f in timeline(("good", 30))]
    timer, events = run(frames + later)
    assert events == []
    assert timer.screen_seconds == pytest.approx(30.0, abs=0.5)
