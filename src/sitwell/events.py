"""What the monitors report, and how it reads on screen."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    """A monitor changed state: `active` True when raised, False when cleared."""

    detector: str
    t: float
    active: bool
    value: float | None  # the measurement the decision used (None if there is none)
    raw: float | None = None  # the reading of that exact frame, without smoothing


def describe(event: Event) -> str:
    verb = "RAISED " if event.active else "CLEARED"
    if event.detector == "break":
        verb = "DUE    " if event.active else "TAKEN  "
        detail = (
            f"{round(event.value, 1):g} min at the screen: look about 6 m away for 20 s"
            if event.active
            else "you looked away long enough; timer restarted"
        )
    elif event.detector == "blink_rate":
        detail = f"{event.value:.0f} blinks per minute"
    elif event.value is None or event.raw is None:
        detail = "tracking lost"
    elif event.detector == "slouch":
        detail = f"neck now {event.raw * 100:.0f}%, average {event.value * 100:.0f}% of baseline"
    else:
        detail = f"face now {event.raw:.2f}x, average {event.value:.2f}x baseline size"
    return f"{verb} {event.detector:<10} ({detail})"
