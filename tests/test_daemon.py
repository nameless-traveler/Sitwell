"""The background app driven by a fake clock, camera and notifier: hours pass in moments."""

import queue
import re

import pytest

from sitwell import posture, synthetic
from sitwell.config import Config, NudgeConfig, PostureConfig
from sitwell.daemon import MESSAGES, NOTICES, Daemon, Request
from sitwell.keypoints import Observation
from sitwell.nudger import Nudger
from sitwell.resources import ModeMeter
from sitwell.sources import CameraError
from sitwell.watcher import Watcher

GOOD = synthetic.generate("good", 1)[0].points
SLOUCH = synthetic.generate("slouch", 1)[0].points
ABSENT = synthetic.generate("absent", 1)[0].points


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class FakeCamera:
    def __init__(self, clock, scene, broken=lambda t: False):
        self.clock, self.scene, self.broken = clock, scene, broken
        self.is_open = False
        self.grabbed_at = []

    def open(self):
        if self.broken(self.clock.now):
            raise CameraError("in use")
        self.is_open = True

    def warm_up(self, frames):
        self.open()

    def release(self):
        self.is_open = False

    def grab(self):
        self.open()
        self.grabbed_at.append(self.clock.now)
        return Observation(self.clock.now, self.scene(self.clock.now))


class FakeNotifier:
    def __init__(self, clock):
        self.clock = clock
        self.sent = []  # reminders that go away by themselves
        self.shown = []  # the posture notification that stays
        self.closed = []

    def send(self, title, body, actions=None):
        self.sent.append((self.clock.now, title, body, actions))

    def show_sticky(self, title, body, actions=None):
        self.shown.append((self.clock.now, title, body, actions))

    def dismiss(self, title, body):
        self.closed.append((self.clock.now, title, body))

    def times(self, kind):
        return [t for t, title, *_ in self.sent if title == MESSAGES[kind][0]]


class Script:
    """Commands at chosen times; waiting just moves the clock forward."""

    def __init__(self, clock, commands, until):
        self.clock, self.commands, self.until = clock, sorted(commands), until
        self.replies = []

    def next(self, timeout):
        if self.commands and self.commands[0][0] <= self.clock.now + timeout:
            at, command = self.commands.pop(0)
            self.clock.now = max(self.clock.now, at)
            reply = queue.SimpleQueue()
            self.replies.append(reply)
            return Request(command, reply)
        self.clock.now += timeout
        return Request("quit", queue.SimpleQueue()) if self.clock.now >= self.until else None


def run(scene, commands=(), until=600.0, nudge=None, broken=lambda t: False):
    nudge = nudge or NudgeConfig()
    clock = Clock()
    camera = FakeCamera(clock, scene, broken)
    notifier = FakeNotifier(clock)
    script = Script(clock, list(commands), until)
    baseline = posture.calibrate(synthetic.generate("good", 30), PostureConfig())
    daemon = Daemon(
        camera,
        Watcher(baseline, Config(), blink=False),
        Nudger(nudge),
        notifier,
        script,
        rate=lambda t: 2.0,
        config=nudge,
        clock=clock,
        meter=ModeMeter(clock=clock, cpu_time=lambda: 0.0),
    )
    daemon.run()
    replies = [reply.get_nowait() for reply in script.replies]
    return daemon, camera, notifier, replies


def always(points):
    return lambda t: points


def test_sustained_bad_posture_never_exceeds_the_configured_nudges():
    _, _, notifier, _ = run(always(SLOUCH), until=3 * 3600)
    shown = [t for t, *_ in notifier.shown]
    assert shown[0] < 60  # shown once when raised, then only reshown after each cooldown
    assert all(b - a >= 600 for a, b in zip(shown, shown[1:], strict=False))
    assert [t for t, title, _ in notifier.closed if title != "Sitwell stopped"] == []
    breaks = notifier.times("break")
    assert breaks and all(b - a >= 600 for a, b in zip(breaks, breaks[1:], strict=False))
    every = [t for t, *_ in notifier.sent]
    assert all(sum(start <= t < start + 3600 for t in every) <= 8 for start in every)  # cap


def test_good_posture_is_left_alone():
    _, _, notifier, _ = run(always(GOOD), until=900)
    assert notifier.sent == [] and notifier.shown == [] and notifier.closed == []


def test_the_posture_notification_offers_snooze_and_pause():
    _, _, notifier, _ = run(always(SLOUCH), until=60)
    assert notifier.shown[-1][1] == NOTICES[("slouch", "too_close")][0]
    assert notifier.shown[-1][3] == {"snooze": "Snooze 5 min", "pause": "Pause"}


def test_it_stays_while_you_slouch_and_closes_when_you_sit_up():
    def scene(t):
        return SLOUCH if t < 60 else GOOD

    _, _, notifier, replies = run(scene, [(50, "status"), (90, "status")], until=300)
    assert 20 <= notifier.shown[0][0] <= 24
    closed = [(t, title) for t, title, _ in notifier.closed]
    assert [title for _, title in closed] == ["Posture looks good"]
    assert 65 <= closed[0][0] <= 72  # 5 s of good posture, plus smoothing
    assert "posture: slouching and too close" in replies[0]
    assert "posture: ok" in replies[1]


def test_a_new_episode_is_shown_even_inside_the_cooldown():
    def scene(t):
        return SLOUCH if t < 60 or 120 <= t < 200 else GOOD

    _, _, notifier, _ = run(scene, until=300)
    assert any(20 <= t <= 26 for t, *_ in notifier.shown)
    assert any(140 <= t <= 146 for t, *_ in notifier.shown)


@pytest.mark.parametrize("command", ["pause", "snooze 5", "quit"])
def test_controls_take_the_posture_notification_down(command):
    _, _, notifier, _ = run(always(SLOUCH), [(60, command)], until=120)
    assert [t for t, *_ in notifier.closed] == [60]


def test_pause_stops_nudges_and_releases_the_camera_until_resume():
    _, camera, notifier, replies = run(
        always(SLOUCH), [(10, "pause"), (100, "status"), (300, "resume")], until=400
    )
    assert "camera is off" in replies[0] and replies[1].startswith("state: paused")
    assert not any(10 < t < 300 for t in camera.grabbed_at)
    times = [t for t, *_ in notifier.shown]
    assert times and min(times) >= 320  # a fresh 20 s of slouching after resuming


def test_snooze_silences_notifications_then_expires():
    _, camera, notifier, replies = run(always(SLOUCH), [(1, "snooze 5"), (200, "status")])
    assert replies[0] == "No notifications for 5 minutes"
    assert "snoozed for 2 more min" in replies[1]
    assert 301 <= min(t for t, *_ in notifier.shown) <= 303
    assert any(100 < t < 200 for t in camera.grabbed_at)  # still watching while snoozed


def test_resume_ends_a_snooze_early():
    _, _, notifier, _ = run(always(SLOUCH), [(1, "snooze"), (60, "resume")], until=120)
    assert min(t for t, *_ in notifier.shown) <= 62


def test_bad_commands_are_answered_politely():
    _, _, _, replies = run(
        always(GOOD), [(1, "snooze soon"), (2, "snooze -4"), (3, "dance")], until=10
    )
    assert "needs a number" in replies[0]
    assert "between 1 and 1440" in replies[1]
    assert "unknown command" in replies[2]


def test_when_nobody_is_there_the_camera_is_released_and_checked_now_and_then():
    def scene(t):
        return ABSENT if 60 <= t < 300 else GOOD

    daemon, camera, notifier, replies = run(scene, [(200, "status"), (320, "status")])
    assert replies[0].startswith("state: away")
    assert replies[1].startswith("state: watching")
    while_away = [t for t in camera.grabbed_at if 130 <= t < 300]
    assert 15 <= len(while_away) <= 18  # one look every 10 s instead of two a second
    assert notifier.sent == []
    assert re.search(r"away +Average CPU .* over 1[89]\d s", daemon.meter.report())


def test_a_busy_camera_is_reported_once_and_retried():
    _, camera, notifier, replies = run(
        always(GOOD), [(100, "status"), (250, "status")], broken=lambda t: 50 <= t < 150
    )
    assert replies[0].startswith("state: no camera")
    assert replies[1].startswith("state: watching")
    assert [title for _, title, *_ in notifier.sent] == ["Sitwell cannot use the camera"]


def test_a_notification_button_gets_an_on_screen_confirmation():
    clock = Clock()
    notifier = FakeNotifier(clock)
    daemon, *_ = run(always(GOOD), until=5)
    daemon._notifier = notifier
    daemon._serve(Request("pause"))  # no reply queue: it came from a button
    assert notifier.sent[0][1:3] == ("Sitwell", "Paused: the camera is off")


@pytest.mark.parametrize("command", ["quit"])
def test_quit_ends_the_loop_and_leaves_the_camera_off(command):
    daemon, camera, _, replies = run(always(GOOD), [(5, command)], until=10_000)
    assert replies[0].startswith("Sitwell stopped") and "Peak RAM" in replies[0]
    assert not camera.is_open
    assert max(camera.grabbed_at) <= 5
