from types import SimpleNamespace

import pytest

from sitwell.resources import ResourceMeter, StageTimer


def test_average_cpu_is_per_core_and_also_shown_as_a_machine_share():
    clock_values = iter([100.0, 110.0])
    usages = iter(
        [
            SimpleNamespace(ru_utime=1.0, ru_stime=0.5, ru_maxrss=100_000),
            SimpleNamespace(ru_utime=1.4, ru_stime=0.69, ru_maxrss=208_896),
            SimpleNamespace(ru_utime=1.4, ru_stime=0.69, ru_maxrss=208_896),
        ]
    )
    meter = ResourceMeter(clock=lambda: next(clock_values), usage=lambda: next(usages), cpu_count=8)
    meter.start()
    report = meter.stop()
    assert report.wall_seconds == pytest.approx(10.0)
    assert report.cpu_seconds == pytest.approx(0.59)
    assert report.avg_cpu_percent == pytest.approx(5.9)  # 100% = one core
    assert report.machine_cpu_percent == pytest.approx(5.9 / 8)  # share of all 8 CPUs
    assert report.peak_ram_mb == pytest.approx(204.0)
    assert report.format() == (
        "Average CPU 5.9% of one core (0.7% of all 8 CPUs)   Peak RAM 204 MB"
    )


def test_stage_timer_adds_up_cpu_time_per_stage():
    ticks = iter([0.0, 0.010, 0.010, 0.040, 0.040, 0.050])
    timer = StageTimer(cpu_time=lambda: next(ticks))
    with timer.stage("capture"):
        pass
    with timer.stage("face"):
        pass
    with timer.stage("capture"):
        pass
    per_frame = timer.breakdown_ms(frames=2, total_cpu_seconds=0.1)
    assert per_frame["capture"] == pytest.approx(10.0)  # (10 ms + 10 ms) / 2 frames
    assert per_frame["face"] == pytest.approx(15.0)
    assert per_frame["total"] == pytest.approx(50.0)
    assert per_frame["other"] == pytest.approx(25.0)  # what the named stages do not explain


def test_stage_timer_counts_time_even_when_the_stage_raises():
    ticks = iter([0.0, 0.004])
    timer = StageTimer(cpu_time=lambda: next(ticks))
    with pytest.raises(RuntimeError), timer.stage("face"):
        raise RuntimeError("boom")
    assert timer.breakdown_ms(1, 0.004)["face"] == pytest.approx(4.0)


def test_breakdown_with_no_frames_is_empty():
    assert StageTimer().breakdown_ms(0, 1.0) == {}


def test_stage_timer_separates_typical_cost_from_a_one_off_start_up_cost():
    # three calls: a slow first call (100 ms), then two normal ones (10 ms each)
    ticks = iter([0.0, 0.100, 0.100, 0.110, 0.110, 0.120])
    timer = StageTimer(cpu_time=lambda: next(ticks))
    for _ in range(3):
        with timer.stage("face"):
            pass
    assert timer.first_ms()["face"] == pytest.approx(100.0)
    assert timer.median_ms()["face"] == pytest.approx(10.0)
    assert timer.breakdown_ms(3, 0.12)["face"] == pytest.approx(40.0)  # the mean hides the split


def test_stage_timer_memory_stays_bounded():
    counter = iter(range(10**6))
    timer = StageTimer(cpu_time=lambda: float(next(counter)))
    for _ in range(StageTimer.RECENT_CALLS * 2):
        with timer.stage("face"):
            pass
    assert len(timer._recent["face"]) == StageTimer.RECENT_CALLS
