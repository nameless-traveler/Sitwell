import numpy as np
import pytest

from sitwell import posture, synthetic
from sitwell.config import PostureConfig
from sitwell.events import describe
from sitwell.keypoints import KEYPOINTS, N_FACE, Observation

CFG = PostureConfig()


# --- helpers ------------------------------------------------------------------------------


def shifted(frames, offset):
    return [Observation(f.t + offset, f.points) for f in frames]


def edited(frames, change):
    out = []
    for frame in frames:
        points = frame.points.copy()
        change(points)
        out.append(Observation(frame.t, points))
    return out


def face_only(frames):
    return edited(frames, lambda p: p.__setitem__(slice(N_FACE, None), np.nan))


def good_baseline(config=CFG):
    return posture.calibrate(synthetic.generate("good", 30), config)


def events_for(frames, config=CFG, baseline=None):
    monitor = posture.PostureMonitor(baseline or good_baseline(config), config)
    return [event for obs in frames for event in monitor.update(obs)]


def raised(events, name):
    return [e for e in events if e.detector == name and e.active]


def cleared(events, name):
    return [e for e in events if e.detector == name and not e.active]


# --- measurements -------------------------------------------------------------------------


def test_measure_reads_face_size_and_neck_ratio():
    m = posture.measure(synthetic.generate("good", 5)[4])
    assert m.face_width == pytest.approx(0.14, abs=0.002)
    assert m.face_height == pytest.approx(0.26, abs=0.002)
    assert m.neck_ratio == pytest.approx(0.874, abs=0.01)


def test_measure_with_nobody_there_is_all_none():
    m = posture.measure(synthetic.generate("absent", 5)[0])
    assert (m.face_width, m.face_height, m.neck_ratio) == (None, None, None)


def test_without_shoulders_only_the_neck_ratio_is_missing():
    m = posture.measure(face_only(synthetic.generate("good", 5))[0])
    assert m.face_width is not None
    assert m.neck_ratio is None


def test_without_a_face_nothing_is_measured():
    frames = edited(
        synthetic.generate("good", 5), lambda p: p.__setitem__(slice(0, N_FACE), np.nan)
    )
    m = posture.measure(frames[0])
    assert m.face_width is None and m.neck_ratio is None


def test_slouching_shrinks_the_neck_ratio_and_leaning_in_grows_the_face():
    good = posture.measure(synthetic.generate("good", 5)[4])
    slouch = posture.measure(synthetic.generate("slouch", 5)[4])
    assert slouch.neck_ratio < 0.8 * good.neck_ratio
    assert slouch.face_height > 1.2 * good.face_height


# --- calibration --------------------------------------------------------------------------


def test_calibration_from_good_posture_finds_the_baseline():
    baseline = good_baseline()
    assert baseline.face_width == pytest.approx(0.14, abs=0.002)
    assert baseline.face_height == pytest.approx(0.26, abs=0.002)
    assert baseline.neck_ratio == pytest.approx(0.874, abs=0.01)
    assert baseline.frames_used == baseline.frames_total == 21  # 5 s at 4 fps, both ends


def test_calibration_uses_only_the_configured_window():
    short = PostureConfig(calibration_seconds=3.0)
    assert posture.calibrate(synthetic.generate("good", 30), short).frames_total == 13


def test_calibration_fails_when_nobody_is_there():
    with pytest.raises(posture.CalibrationError, match="only 0 of"):
        posture.calibrate(synthetic.generate("absent", 30), CFG)


def test_calibration_fails_with_too_few_frames():
    with pytest.raises(posture.CalibrationError, match="face was found in only 5"):
        posture.calibrate(synthetic.generate("good", 30)[:5], CFG)


def test_calibration_fails_when_the_face_is_lost_half_the_time():
    frames = synthetic.generate("good", 30)
    mixed = [f if i % 2 == 0 else synthetic.generate("absent", 1)[0] for i, f in enumerate(frames)]
    with pytest.raises(posture.CalibrationError, match="face was found in only"):
        posture.calibrate(mixed, CFG)


def test_calibration_fails_when_you_move_around():
    factors = [1.0, 1.3, 0.8, 1.2, 0.9, 1.4]  # the face keeps getting bigger and smaller

    def scaled(frame, factor):
        points = frame.points.copy()
        points[:N_FACE, 0] = 0.5 + (points[:N_FACE, 0] - 0.5) * factor
        points[:N_FACE, 1] = 0.45 + (points[:N_FACE, 1] - 0.45) * factor
        return Observation(frame.t, points)

    frames = synthetic.generate("good", 30)
    restless = [scaled(f, factors[i % len(factors)]) for i, f in enumerate(frames)]
    with pytest.raises(posture.CalibrationError, match="moved too much"):
        posture.calibrate(restless, CFG)


def test_a_few_stray_frames_do_not_spoil_a_calibration():
    frames = synthetic.generate("good", 30)
    strays = synthetic.generate("lean_in", 30)
    mostly_steady = [strays[i] if i in (3, 11) else f for i, f in enumerate(frames)]
    baseline = posture.calibrate(mostly_steady, CFG)
    assert baseline.face_height == pytest.approx(0.26, abs=0.002)


def test_calibration_without_shoulders_turns_slouch_detection_off():
    baseline = posture.calibrate(face_only(synthetic.generate("good", 30)), CFG)
    assert baseline.neck_ratio is None
    assert baseline.face_height == pytest.approx(0.26, abs=0.002)


def test_baseline_survives_saving_and_loading(tmp_path):
    baseline = good_baseline()
    path = tmp_path / "sub" / "baseline.json"
    posture.save_baseline(path, baseline)
    assert posture.load_baseline(path) == baseline


def test_baseline_without_neck_round_trips(tmp_path):
    baseline = posture.calibrate(face_only(synthetic.generate("good", 30)), CFG)
    path = tmp_path / "b.json"
    posture.save_baseline(path, baseline)
    assert posture.load_baseline(path).neck_ratio is None


def test_missing_baseline_tells_you_to_calibrate(tmp_path):
    with pytest.raises(posture.CalibrationError, match="sitwell calibrate"):
        posture.load_baseline(tmp_path / "nope.json")


@pytest.mark.parametrize(
    "content", ["not json", '{"format": "other"}', '{"format": "sitwell-baseline"}']
)
def test_unreadable_baselines_are_rejected(tmp_path, content):
    path = tmp_path / "b.json"
    path.write_text(content)
    with pytest.raises(posture.CalibrationError, match="unreadable baseline"):
        posture.load_baseline(path)


def test_baseline_path_follows_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("SITWELL_BASELINE", str(tmp_path / "mine.json"))
    assert posture.baseline_path() == tmp_path / "mine.json"
    monkeypatch.delenv("SITWELL_BASELINE")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert posture.baseline_path() == tmp_path / "data" / "sitwell" / "baseline.json"


# --- the debouncing detector, on scripted values ------------------------------------------


def make_detector(**overrides):
    settings = {
        "bad_seconds": 4.0,
        "recover_seconds": 2.0,
        "smooth_seconds": 0.01,  # almost no smoothing, so values pass straight through
        "gap_seconds": 3.0,
    }
    config = PostureConfig(**{**settings, **overrides})
    return posture.Detector("test", lambda v: v >= 1.2, lambda v: v <= 1.1, config)


def feed(detector, values, start=0.0, dt=0.25):
    events = []
    for i, value in enumerate(values):
        event = detector.update(start + i * dt, value)
        if event:
            events.append(event)
    return events


def test_sustained_bad_posture_raises_exactly_one_event_at_the_configured_time():
    detector = make_detector()
    events = feed(detector, [1.0] * 4 + [1.5] * 40)
    assert len(events) == 1
    assert events[0].active
    assert events[0].t == pytest.approx(5.0)  # the bad streak began at 1.0 s; 4 s later


def test_nothing_is_raised_before_the_configured_time():
    assert feed(make_detector(), [1.5] * 16) == []  # 3.75 s of bad posture


def test_a_brief_glitch_raises_nothing():
    events = feed(make_detector(), [1.0] * 4 + [1.5] * 12 + [1.0] * 20)
    assert events == []


def test_recovery_clears_the_state():
    detector = make_detector()
    events = feed(detector, [1.5] * 20 + [1.0] * 20)
    assert [e.active for e in events] == [True, False]
    assert events[1].t == pytest.approx(7.0)  # good posture from 5.0 s, plus 2 s
    assert not detector.active


def test_a_short_recovery_does_not_clear_it():
    detector = make_detector()
    events = feed(detector, [1.5] * 20 + [1.0] * 6 + [1.5] * 10)
    assert [e.active for e in events] == [True]
    assert detector.active


def test_values_between_the_two_thresholds_change_nothing():
    detector = make_detector()
    assert feed(detector, [1.15] * 80) == []  # never clearly bad
    detector = make_detector()
    events = feed(detector, [1.5] * 20 + [1.15] * 80)
    assert [e.active for e in events] == [True]  # never clearly good


def test_bad_posture_can_be_raised_again_after_recovery():
    events = feed(make_detector(), ([1.5] * 24 + [1.0] * 12) * 2)
    assert [e.active for e in events] == [True, False, True, False]


def test_missing_frames_inside_the_tolerated_gap_do_not_break_a_streak():
    values = [1.5] * 5 + [None] * 8 + [1.5] * 20  # 2 s without data, under the 3 s gap
    events = feed(make_detector(), values)
    assert [e.active for e in events] == [True]
    assert events[0].t == pytest.approx(4.0)


def test_losing_track_for_too_long_clears_the_state_and_starts_over():
    detector = make_detector()
    events = feed(detector, [1.5] * 20 + [None] * 16)
    assert [e.active for e in events] == [True, False]
    assert events[1].value is None
    assert feed(detector, [1.5] * 12, start=30.0) == []  # 3 s: a fresh streak, not yet 4 s
    assert [e.active for e in feed(detector, [1.5] * 8, start=33.0)] == [True]


def test_smoothing_lets_twitchy_but_mostly_bad_posture_count():
    twitchy = [1.0, 1.5] * 32  # averages 1.25, above the 1.2 line
    assert feed(make_detector(smooth_seconds=0.01), twitchy) == []
    assert [e.active for e in feed(make_detector(smooth_seconds=1.5), twitchy)] == [True]


def test_a_single_wild_frame_is_not_enough():
    detector = make_detector(bad_seconds=1.5, smooth_seconds=1.5)
    assert feed(detector, [1.0] * 8 + [3.0] + [1.0] * 40) == []


# --- the monitor, on the synthetic fixtures -----------------------------------------------


def test_good_posture_raises_nothing():
    assert events_for(synthetic.generate("good", 30)) == []


def test_good_posture_stays_quiet_for_a_long_time_too():
    assert events_for(synthetic.generate("good", 300)) == []


def test_nobody_there_raises_nothing():
    assert events_for(synthetic.generate("absent", 30)) == []


def test_sustained_slouching_raises_one_event_per_detector():
    events = events_for(synthetic.generate("slouch", 30))
    assert len(raised(events, "slouch")) == 1
    assert len(raised(events, "too_close")) == 1
    assert cleared(events, "slouch") == [] and cleared(events, "too_close") == []
    assert 20.0 <= raised(events, "slouch")[0].t <= 24.0  # 20 s of bad posture plus smoothing


def test_leaning_in_triggers_only_the_distance_detector():
    events = events_for(synthetic.generate("lean_in", 30))
    assert len(raised(events, "too_close")) == 1
    assert raised(events, "slouch") == []


def test_hunching_triggers_only_the_slouch_detector():
    events = events_for(synthetic.generate("hunch", 30))
    assert len(raised(events, "slouch")) == 1
    assert raised(events, "too_close") == []


def test_the_episode_ignores_the_glitch_then_raises_once_and_recovers():
    events = events_for(synthetic.generate("episode"))
    assert min(e.t for e in events) > 30.0  # the 2 s glitch at 10 s raised nothing
    for name in ("slouch", "too_close"):
        assert len(raised(events, name)) == 1
        assert len(cleared(events, name)) == 1
        assert raised(events, name)[0].t < cleared(events, name)[0].t
    assert cleared(events, "slouch")[0].t >= 55.0  # recovery began at 50 s


def test_a_slouch_shorter_than_the_threshold_raises_nothing():
    frames = synthetic.generate("good", 10) + shifted(synthetic.generate("slouch", 15), 10.25)
    assert events_for(frames) == []


def test_turning_your_head_does_not_look_like_leaning_in():
    def turn(points):  # the face gets narrower but not taller
        for name in ("cheek_left", "cheek_right"):
            row = KEYPOINTS.index(name)
            points[row, 0] = 0.5 + (points[row, 0] - 0.5) * 0.8

    assert events_for(edited(synthetic.generate("good", 60), turn)) == []


def test_tilting_your_head_up_or_down_does_not_look_like_leaning_in():
    def tilt(points):  # the face gets shorter but not wider
        for name in ("forehead", "chin"):
            row = KEYPOINTS.index(name)
            points[row, 1] = 0.43 + (points[row, 1] - 0.43) * 0.85

    frames = edited(synthetic.generate("good", 60), tilt)
    assert raised(events_for(frames), "too_close") == []


def test_without_shoulders_only_the_distance_detector_works():
    frames = face_only(synthetic.generate("slouch", 30))
    events = events_for(frames)
    assert len(raised(events, "too_close")) == 1
    assert raised(events, "slouch") == []


def test_a_baseline_without_a_neck_turns_slouch_detection_off():
    baseline = posture.calibrate(face_only(synthetic.generate("good", 30)), CFG)
    monitor = posture.PostureMonitor(baseline, CFG)
    assert monitor.slouch is None
    events = [e for obs in synthetic.generate("hunch", 30) for e in monitor.update(obs)]
    assert events == []
    assert "off" in monitor.status_line(30.0)


def test_thresholds_come_from_the_config():
    relaxed = PostureConfig(close_ratio=1.4)
    assert raised(events_for(synthetic.generate("lean_in", 30), relaxed), "too_close") == []
    quick = PostureConfig(bad_seconds=5.0)
    assert 5.0 <= raised(events_for(synthetic.generate("slouch", 30), quick), "slouch")[0].t <= 9.0


def test_status_line_and_event_descriptions_are_readable():
    monitor = posture.PostureMonitor(good_baseline(), CFG)
    events = []
    for obs in synthetic.generate("slouch", 30):
        events += monitor.update(obs)
    line = monitor.status_line(30.0)
    assert "neck 6" in line and "ALERT" in line
    slouch = raised(events, "slouch")[0]
    assert describe(slouch).startswith("RAISED  slouch")
    assert "of baseline" in describe(slouch)
    lost = posture.Event("slouch", 9.0, False, None)
    assert "tracking lost" in describe(lost)


def test_an_event_carries_the_reading_of_the_exact_frame_that_raised_it():
    detector = make_detector(bad_seconds=1.0, smooth_seconds=1.5)
    assert feed(detector, [1.5] * 4) == []
    event = detector.update(1.0, 3.0)  # a different reading on the triggering frame
    assert event.active
    assert event.raw == 3.0  # that frame
    assert 1.5 < event.value < 3.0  # the smoothed average that the decision used


def test_alerts_and_status_show_both_the_current_reading_and_the_average():
    event = posture.Event("slouch", 1.0, True, 0.69, 0.48)
    assert "neck now 48%, average 69% of baseline" in describe(event)
    close = posture.Event("too_close", 1.0, True, 1.68, 1.91)
    assert "face now 1.91x, average 1.68x" in describe(close)
    monitor = posture.PostureMonitor(good_baseline(), CFG)
    for obs in synthetic.generate("slouch", 2):
        monitor.update(obs)
    assert "(avg " in monitor.status_line(2.0)
    limits = monitor.limits_line(CFG)
    assert "85% of baseline" in limits and "1.20x" in limits and "20 s" in limits


def test_calibration_remembers_how_open_your_eyes_are(tmp_path):
    baseline = good_baseline()
    assert baseline.eye_ratio == pytest.approx(0.30, abs=0.01)
    path = tmp_path / "b.json"
    posture.save_baseline(path, baseline)
    old = path.read_text().replace('"eye_ratio"', '"unused"')  # a baseline made before S3
    path.write_text(old)
    assert posture.load_baseline(path).eye_ratio is None
