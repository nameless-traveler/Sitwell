"""Decides when an event is worth a notification: cooldowns, an hourly cap and snooze."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from sitwell.config import NudgeConfig
from sitwell.events import Event

HOUR = 3600.0


class Nudger:
    """While a problem stays active it is mentioned again, but at most once per cooldown."""

    def __init__(self, config: NudgeConfig) -> None:
        self._cfg = config
        self._active: set[str] = set()
        self._last_sent: dict[str, float] = {}
        self._sent: deque[float] = deque()
        self.snoozed_until: float | None = None

    def handle(self, event: Event) -> None:
        if event.active:
            self._active.add(event.detector)
        else:
            self._active.discard(event.detector)

    def is_active(self, kind: str) -> bool:
        return kind in self._active

    def forget(self, kinds: Iterable[str]) -> None:
        self._active.difference_update(kinds)

    def snooze(self, now: float, minutes: float) -> None:
        self.snoozed_until = now + minutes * 60

    def snooze_left(self, now: float) -> float:
        """Seconds of snooze remaining (0 when not snoozed)."""
        if self.snoozed_until is not None and now >= self.snoozed_until:
            self.snoozed_until = None
        return 0.0 if self.snoozed_until is None else self.snoozed_until - now

    def due(self, now: float, skip: Iterable[str] = ()) -> list[str]:
        """The kinds to notify right now. Calling this counts them as sent."""
        if self.snooze_left(now):
            return []
        while self._sent and now - self._sent[0] >= HOUR:
            self._sent.popleft()
        kinds = []
        # longest-waiting first, so no kind is starved when the hourly cap is tight
        waiting = self._active.difference(skip)
        for kind in sorted(waiting, key=lambda k: (self._last_sent.get(k, -HOUR), k)):
            last = self._last_sent.get(kind)
            if last is not None and now - last < self._cfg.cooldown_minutes * 60:
                continue
            if len(self._sent) >= self._cfg.max_nudges_per_hour:
                break
            self._last_sent[kind] = now
            self._sent.append(now)
            kinds.append(kind)
        return kinds
