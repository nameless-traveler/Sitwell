"""Posture, breaks and blinks together: what `watch` and the background app both use."""

from __future__ import annotations

from sitwell.breaks import BreakTimer
from sitwell.config import Config
from sitwell.events import Event
from sitwell.eyes import BlinkTracker
from sitwell.keypoints import Observation
from sitwell.posture import Baseline, PostureMonitor

# Detectors whose state is meaningless after a pause or an absence.
RESETTABLE = ("slouch", "too_close", "blink_rate")


class Watcher:
    def __init__(self, baseline: Baseline, config: Config, blink: bool = True) -> None:
        self._baseline = baseline
        self._config = config
        self._blink = blink
        self.breaks = BreakTimer(config.breaks)
        self.reset()

    def reset(self) -> None:
        """Forget posture and blink history. The break timer keeps its own count."""
        self.posture = PostureMonitor(self._baseline, self._config.posture)
        self.blinks = None
        if self._blink:
            self.blinks = BlinkTracker(
                self._config.blink, self._config.breaks.turned_away, self._baseline.eye_ratio
            )

    def update(self, obs: Observation) -> list[Event]:
        events = self.posture.update(obs)
        events.append(self.breaks.update(obs))
        if self.blinks is not None:
            events.append(self.blinks.update(obs))
        return [event for event in events if event is not None]

    def status(self, t: float) -> str:
        if self.blinks is None:
            blink = "off"
        else:
            blink = "measuring" if self.blinks.rate is None else f"{self.blinks.rate:.0f}/min"
        minutes, seconds = divmod(int(self.breaks.remaining_seconds), 60)
        rest = "DUE" if self.breaks.due else f"in {minutes}:{seconds:02d}"
        return f"{self.posture.status_line(t)} | blinks {blink} | break {rest}"
