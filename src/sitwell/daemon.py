"""The background app: watch, nudge, step aside when nobody is there, obey the controls.

One thread does the camera work. Commands arrive on a queue, and waiting on that queue is also
how the loop sleeps between frames, so a command takes effect at once.
"""

from __future__ import annotations

import logging
import queue
import time
from collections.abc import Callable
from dataclasses import dataclass

from sitwell.config import NudgeConfig
from sitwell.nudger import Nudger
from sitwell.resources import ModeMeter
from sitwell.sources import CameraError
from sitwell.watcher import RESETTABLE, Watcher

log = logging.getLogger("sitwell")

WATCHING, AWAY, PAUSED, NO_CAMERA = "watching", "away", "paused", "no camera"
STOPPED_BECAUSE = {PAUSED: "paused", AWAY: "waiting for you", NO_CAMERA: "without a camera"}
WARMUP_FRAMES = 5  # a freshly opened camera needs a moment to set its exposure
CAMERA_RETRY_SECONDS = 30.0
MAX_EMPTY_READS = 5

# Reminders that come and go.
MESSAGES = {
    "blink_rate": ("Remember to blink", "You are blinking less than usual."),
    "break": ("Time for a break", "Look about 6 m away for 20 seconds."),
}

# Posture is different: one notification stays on screen for as long as the problem does.
POSTURE = ("slouch", "too_close")
NOTICES = {
    ("slouch",): ("Sit up a little", "You are slouching. This stays until you sit up."),
    ("too_close",): ("Move back a bit", "You are too close. This stays until you move back."),
    POSTURE: ("Sit up and move back", "You are slouching and too close. This stays until fixed."),
}


@dataclass
class Request:
    command: str
    reply: queue.SimpleQueue | None = None  # None: came from a notification button


class Requests:
    def __init__(self) -> None:
        self._queue: queue.SimpleQueue[Request] = queue.SimpleQueue()  # safe in signal handlers

    def put(self, command: str, reply: queue.SimpleQueue | None = None) -> None:
        self._queue.put(Request(command, reply))

    def ask(self, command: str, timeout: float = 5.0) -> str:
        """Used by the control server's thread: queue a command and wait for the answer."""
        reply: queue.SimpleQueue[str] = queue.SimpleQueue()
        self.put(command, reply)
        try:
            return reply.get(timeout=timeout)
        except queue.Empty:
            return "Sitwell is busy, try again"

    def next(self, timeout: float) -> Request | None:
        try:
            if timeout <= 0:
                return self._queue.get_nowait()
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None


class Daemon:
    def __init__(
        self,
        camera,
        watcher: Watcher,
        nudger: Nudger,
        notifier,
        requests,
        rate: Callable[[float], float],
        config: NudgeConfig,
        clock: Callable[[], float] = time.monotonic,
        meter: ModeMeter | None = None,
    ) -> None:
        self._camera = camera
        self._watcher = watcher
        self._nudger = nudger
        self._notifier = notifier
        self._requests = requests
        self._rate = rate
        self._cfg = config
        self._clock = clock
        self.meter = meter or ModeMeter()
        self.mode = WATCHING
        self._running = False
        self._start = self._last_present = self._next_frame = 0.0
        self._empty_reads = 0
        self._notice: tuple[str, ...] = ()  # what the posture notification says now
        self._notice_at = 0.0

    # --- the loop -------------------------------------------------------------------------

    def run(self) -> None:
        self._running = True
        self._start = self._last_present = self._next_frame = self._clock()
        self.meter.switch(self.mode)
        try:
            while self._running:
                wait = 1.0 if self.mode == PAUSED else max(self._next_frame - self._clock(), 0.0)
                request = self._requests.next(wait)
                if request is not None:
                    self._serve(request)
                elif self.mode != PAUSED and self._clock() >= self._next_frame:
                    self._step()
        finally:
            self._camera.release()
            self._close_notice("Sitwell stopped", "The camera is off.")

    def _set_mode(self, mode: str) -> None:
        if mode != self.mode:
            log.info("mode: %s -> %s", self.mode, mode)
            self.mode = mode
            self.meter.switch(mode)

    def _step(self) -> None:
        try:
            if self.mode == AWAY:
                self._camera.open()
                self._camera.warm_up(WARMUP_FRAMES)
            obs = self._camera.grab()
            if obs is None:
                self._empty_reads += 1
                if self._empty_reads >= MAX_EMPTY_READS:
                    raise CameraError("the camera stopped delivering frames")
                self._next_frame = self._clock() + 0.5
                return
        except CameraError as exc:
            self._camera_failed(exc)
            return
        self._empty_reads = 0
        now = self._clock()
        if self.mode == NO_CAMERA:
            self._last_present = now
            self._set_mode(WATCHING)
        for event in self._watcher.update(obs):
            self._nudger.handle(event)
            log.info("%s %s", event.detector, "raised" if event.active else "cleared")
        if obs.present:
            self._last_present = now

        if self.mode == AWAY:
            if obs.present:
                self._set_mode(WATCHING)
                self._next_frame = now
            else:
                self._camera.release()
                self._next_frame = now + self._cfg.away_check_seconds
        elif now - self._last_present >= self._cfg.away_after_seconds:
            self._step_aside(AWAY)
            self._next_frame = now + self._cfg.away_check_seconds
        else:
            interval = 1.0 / self._rate(now - self._start)
            self._next_frame = max(self._next_frame + interval, self._clock())

        if self.mode == WATCHING:
            for kind in self._nudger.due(now, skip=POSTURE):
                self._nudge(kind)
            self._update_notice(now, obs.present)

    def _step_aside(self, mode: str) -> None:
        """Stop looking: release the camera and drop state that would be stale on return."""
        self._camera.release()
        self._close_notice("Posture alert closed", f"Sitwell is {STOPPED_BECAUSE[mode]}.")
        self._watcher.reset()
        self._nudger.forget(RESETTABLE)
        self._set_mode(mode)

    def _camera_failed(self, exc: Exception) -> None:
        self._empty_reads = 0
        if self.mode != NO_CAMERA:
            log.warning("camera unavailable: %s", exc)
            self._step_aside(NO_CAMERA)
            self._notifier.send(
                "Sitwell cannot use the camera",
                "Is another app using it? Trying again every 30 seconds.",
            )
        self._camera.release()
        self._next_frame = self._clock() + CAMERA_RETRY_SECONDS

    def _nudge(self, kind: str) -> None:
        title, body = MESSAGES[kind]
        log.info("notify: %s", kind)
        self._notifier.send(title, body, self._actions())

    def _actions(self) -> dict[str, str]:
        return {"snooze": f"Snooze {self._cfg.snooze_minutes:g} min", "pause": "Pause"}

    def _posture_problems(self) -> tuple[str, ...]:
        return tuple(kind for kind in POSTURE if self._nudger.is_active(kind))

    def _update_notice(self, now: float, present: bool) -> None:
        """Keep the on-screen posture notification matching what is wrong right now."""
        wanted = () if self._nudger.snooze_left(now) else self._posture_problems()
        if not wanted:
            body = "Thanks for fixing it." if present else "You are out of view."
            self._close_notice("Posture looks good" if present else "Posture alert closed", body)
            return
        # Show it when the problem changes, and again after a cooldown in case it was dismissed.
        if wanted != self._notice or now - self._notice_at >= self._cfg.cooldown_minutes * 60:
            title, body = NOTICES[wanted]
            log.info("notify: %s", " and ".join(wanted))
            self._notifier.show_sticky(title, body, self._actions())
            self._notice, self._notice_at = wanted, now

    def _close_notice(self, title: str, body: str) -> None:
        if self._notice:
            self._notifier.dismiss(title, body)
            self._notice = ()

    # --- controls -------------------------------------------------------------------------

    def _serve(self, request: Request) -> None:
        reply = self.handle(request.command)
        if request.reply is not None:
            request.reply.put(reply)
        else:  # a notification button: confirm on screen
            self._notifier.send("Sitwell", reply)

    def handle(self, command: str) -> str:
        name, _, argument = command.partition(" ")
        now = self._clock()
        log.info("command: %s", command)
        if name == "pause":
            if self.mode != PAUSED:
                self._step_aside(PAUSED)
            return "Paused: the camera is off"
        if name == "resume":
            self._nudger.snoozed_until = None
            if self.mode == PAUSED:
                self._set_mode(WATCHING)
                self._last_present = self._next_frame = now
            return "Watching"
        if name == "snooze":
            try:
                minutes = float(argument) if argument else self._cfg.snooze_minutes
            except ValueError:
                return f"snooze needs a number of minutes, not {argument!r}"
            if not 0 < minutes <= 24 * 60:
                return "snooze needs between 1 and 1440 minutes"
            self._nudger.snooze(now, minutes)
            self._close_notice("Posture alert closed", f"Snoozed for {minutes:g} minutes.")
            return f"No notifications for {minutes:g} minutes"
        if name == "quit":
            self._running = False
            return f"Sitwell stopped\n{self.meter.report()}"
        if name == "status":
            return self.status()
        return f"unknown command {name!r}"

    def status(self) -> str:
        first = f"state: {self.mode}"
        left = self._nudger.snooze_left(self._clock())
        if left:
            first += f" | notifications snoozed for {left / 60:.0f} more min"
        if self.mode == WATCHING:
            names = {"slouch": "slouching", "too_close": "too close"}
            problems = " and ".join(names[kind] for kind in self._posture_problems())
            first += f"\nposture: {problems or 'ok'}"
        return f"{first}\n{self.meter.report()}"
