"""The 20-20-20 rule: every 20 minutes at the screen, look far away for 20 seconds."""

from __future__ import annotations

from sitwell.config import BreakConfig
from sitwell.events import Event
from sitwell.eyes import is_looking
from sitwell.keypoints import Observation

BLIP_SECONDS = 1.5  # a glance back shorter than this does not end a break


class BreakTimer:
    """Counts only time spent looking at the screen; a long enough look away restarts it."""

    def __init__(self, config: BreakConfig) -> None:
        self._cfg = config
        self.screen_seconds = 0.0
        self.due = False
        self._last_t: float | None = None
        self._away_since: float | None = None
        self._back_since: float | None = None

    @property
    def remaining_seconds(self) -> float:
        return max(self._cfg.break_every_minutes * 60 - self.screen_seconds, 0.0)

    def _rested(self, t: float) -> Event | None:
        was_due = self.due
        self.screen_seconds, self.due = 0.0, False
        self._away_since = self._back_since = None
        return Event("break", t, False, None) if was_due else None

    def update(self, obs: Observation) -> Event | None:
        cfg, t = self._cfg, obs.t
        dt = 0.0 if self._last_t is None else t - self._last_t
        self._last_t = t
        if dt >= cfg.break_away_seconds:  # no frames for a whole break: you were not there
            return self._rested(t)
        if is_looking(obs, cfg.turned_away):
            if self._away_since is None:
                self.screen_seconds += dt
            else:
                self._back_since = t if self._back_since is None else self._back_since
                if t - self._back_since >= BLIP_SECONDS:
                    self._away_since = self._back_since = None
        else:
            self._back_since = None
            self._away_since = t - dt if self._away_since is None else self._away_since
            if t - self._away_since >= cfg.break_away_seconds:
                return self._rested(t)
        if not self.due and self.screen_seconds >= cfg.break_every_minutes * 60:
            self.due = True
            return Event("break", t, True, self.screen_seconds / 60)
        return None
