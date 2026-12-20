"""Measure the run's CPU and RAM, using only the standard library (Linux)."""

from __future__ import annotations

import os
import resource
import statistics
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(frozen=True)
class ResourceReport:
    wall_seconds: float
    cpu_seconds: float  # CPU time used by this process, summed over all its threads
    peak_ram_mb: float
    cpu_count: int = 1

    @property
    def avg_cpu_percent(self) -> float:
        """Average CPU where 100% means one full core (like `top` and `htop` per process)."""
        return 100.0 * self.cpu_seconds / self.wall_seconds

    @property
    def machine_cpu_percent(self) -> float:
        """The same load as a share of every CPU (like a system-wide Task Manager total)."""
        return self.avg_cpu_percent / self.cpu_count

    def format(self) -> str:
        return (
            f"Average CPU {self.avg_cpu_percent:.1f}% of one core "
            f"({self.machine_cpu_percent:.1f}% of all {self.cpu_count} CPUs)   "
            f"Peak RAM {self.peak_ram_mb:.0f} MB"
        )


class ResourceMeter:
    """Measures this process only (not other programs): CPU time over wall time, and peak RAM."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        usage: Callable[[], resource.struct_rusage] | None = None,
        cpu_count: int | None = None,
    ) -> None:
        self._clock = clock
        self._usage = usage or (lambda: resource.getrusage(resource.RUSAGE_SELF))
        self._cpu_count = cpu_count or os.cpu_count() or 1
        self._t0 = 0.0
        self._cpu0 = 0.0

    def _cpu_seconds(self) -> float:
        usage = self._usage()
        return usage.ru_utime + usage.ru_stime

    def start(self) -> None:
        self._t0 = self._clock()
        self._cpu0 = self._cpu_seconds()

    def stop(self) -> ResourceReport:
        wall = max(self._clock() - self._t0, 1e-9)
        cpu = self._cpu_seconds() - self._cpu0
        peak_kb = self._usage().ru_maxrss  # kilobytes on Linux
        return ResourceReport(wall, cpu, peak_kb / 1024, self._cpu_count)


class StageTimer:
    """Adds up the CPU time (all threads) spent in named stages, to show where it goes."""

    RECENT_CALLS = 2000  # enough for a steady median without growing forever

    def __init__(self, cpu_time: Callable[[], float] = time.process_time) -> None:
        self._cpu_time = cpu_time
        self._total: dict[str, float] = {}
        self._first: dict[str, float] = {}
        self._recent: dict[str, deque[float]] = {}

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        start = self._cpu_time()
        try:
            yield
        finally:
            spent = self._cpu_time() - start
            self._total[name] = self._total.get(name, 0.0) + spent
            self._first.setdefault(name, spent)
            self._recent.setdefault(name, deque(maxlen=self.RECENT_CALLS)).append(spent)

    def breakdown_ms(self, frames: int, total_cpu_seconds: float) -> dict[str, float]:
        """CPU milliseconds per frame for each stage, then 'other' (the rest) and 'total'."""
        if frames <= 0:
            return {}
        per_frame = {name: 1000 * s / frames for name, s in self._total.items()}
        total = 1000 * total_cpu_seconds / frames
        per_frame["other"] = max(total - sum(per_frame.values()), 0.0)
        per_frame["total"] = total
        return per_frame

    def median_ms(self) -> dict[str, float]:
        """The typical CPU milliseconds of one call to each stage, ignoring rare spikes."""
        return {name: 1000 * statistics.median(v) for name, v in self._recent.items()}

    def first_ms(self) -> dict[str, float]:
        """CPU milliseconds of the very first call to each stage (shows start-up costs)."""
        return {name: 1000 * s for name, s in self._first.items()}
