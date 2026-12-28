from sitwell.config import NudgeConfig
from sitwell.events import Event
from sitwell.nudger import Nudger


def raised(kind):
    return Event(kind, 0.0, True, 1.0)


def test_an_active_problem_is_repeated_only_after_the_cooldown():
    nudger = Nudger(NudgeConfig(cooldown_minutes=10))
    nudger.handle(raised("slouch"))
    assert nudger.due(0) == ["slouch"]
    assert nudger.due(599) == []
    assert nudger.due(600) == ["slouch"]


def test_a_cleared_problem_stops_and_the_cooldown_still_applies():
    nudger = Nudger(NudgeConfig())
    nudger.handle(raised("slouch"))
    nudger.due(0)
    nudger.handle(Event("slouch", 1.0, False, 1.0))
    assert nudger.due(700) == []
    nudger.handle(raised("slouch"))
    assert nudger.due(700) == ["slouch"]
    nudger.handle(Event("slouch", 2.0, False, 1.0))
    nudger.handle(raised("slouch"))  # raised again straight away
    assert nudger.due(701) == []


def test_the_hourly_cap_covers_all_kinds_together():
    nudger = Nudger(NudgeConfig(cooldown_minutes=1, max_nudges_per_hour=3))
    for kind in ("slouch", "too_close", "break", "blink_rate"):
        nudger.handle(raised(kind))
    assert len(nudger.due(0)) == 3
    assert nudger.due(120) == []
    assert len(nudger.due(3600)) == 3


def test_snooze_silences_then_expires():
    nudger = Nudger(NudgeConfig())
    nudger.handle(raised("slouch"))
    nudger.snooze(0, 30)
    assert nudger.due(10) == [] and nudger.snooze_left(10) == 1790
    assert nudger.due(1799) == []
    assert nudger.due(1800) == ["slouch"]
    assert nudger.snoozed_until is None
