import signal
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from sitwell import __version__, cli, posture, recording, synthetic
from sitwell.cli import main
from sitwell.keypoints import N_FACE, Observation
from sitwell.sources import ReplaySource

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def isolated_files(monkeypatch, tmp_path):
    """Never touch the real settings, baseline or models during tests."""
    for name in ("SITWELL_CONFIG", "SITWELL_BASELINE", "SITWELL_MODELS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    with tempfile.TemporaryDirectory(prefix="sw") as folder:  # socket paths must be short
        monkeypatch.setenv("SITWELL_SOCKET", f"{folder}/s")
        yield


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help_and_succeeds(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    for command in ("doctor", "run", "record", "replay", "synth", "calibrate", "posture", "config"):
        assert command in out


def test_doctor_command_reports_environment(capsys, tmp_path):
    code = main(["doctor", "--models-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert "mediapipe" in out
    assert "session" in out
    assert "models dir" in out
    assert "MISSING" in out  # nothing downloaded in the empty folder
    assert code == 0


def test_replay_prints_a_summary_and_digest(capsys):
    assert main(["replay", str(FIXTURES / "good.jsonl")]) == 0
    out = capsys.readouterr().out
    assert "frames      120" in out
    assert "face found  100%" in out
    assert "digest" in out


def test_replaying_a_fixture_twice_prints_identical_output(capsys):
    main(["replay", str(FIXTURES / "slouch.jsonl")])
    first = capsys.readouterr().out
    main(["replay", str(FIXTURES / "slouch.jsonl")])
    assert capsys.readouterr().out == first


def test_different_fixtures_have_different_digests(capsys):
    main(["replay", str(FIXTURES / "good.jsonl")])
    good = capsys.readouterr().out
    main(["replay", str(FIXTURES / "absent.jsonl")])
    absent = capsys.readouterr().out
    assert good != absent
    assert "face found  0%" in absent


def test_replay_of_a_missing_file_fails_cleanly(capsys, tmp_path):
    assert main(["replay", str(tmp_path / "nope.jsonl")]) == 2
    assert "sitwell:" in capsys.readouterr().err


def test_synth_writes_the_same_file_as_the_committed_fixture(tmp_path):
    out = tmp_path / "good.jsonl"
    assert main(["synth", "good", str(out)]) == 0
    assert out.read_text() == (FIXTURES / "good.jsonl").read_text()


def test_run_reports_frames_and_resources(monkeypatch, capsys):
    monkeypatch.setattr(cli, "open_live_source", lambda args: ReplaySource(FIXTURES / "good.jsonl"))
    assert main(["run", "--seconds", "5"]) == 0
    out = capsys.readouterr().out
    assert "frames      21" in out  # 0.0 s to 5.0 s at 4 fps
    assert "Average CPU" in out and "Peak RAM" in out


def test_record_writes_a_loadable_recording(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "open_live_source", lambda args: ReplaySource(FIXTURES / "good.jsonl"))
    out = tmp_path / "recordings" / "r.jsonl"
    assert main(["record", str(out), "--seconds", "2"]) == 0
    loaded = recording.read_recording(out)
    assert len(loaded.observations) == 9
    assert loaded.meta["source"] == "camera"
    assert "no images" in capsys.readouterr().out


def test_missing_models_fail_with_download_commands(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("SITWELL_MODELS", str(tmp_path))
    assert main(["run", "--seconds", "1"]) == 2
    err = capsys.readouterr().err
    assert "Missing model" in err
    assert "curl -L" in err


def test_no_pose_only_needs_the_face_model(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("SITWELL_MODELS", str(tmp_path))
    main(["run", "--no-pose"])
    err = capsys.readouterr().err
    assert "face_landmarker.task" in err
    assert "pose_landmarker_lite.task" not in err


def test_synthetic_kinds_are_all_offered():
    assert set(synthetic.KINDS) == {
        "good",
        "slouch",
        "absent",
        "lean_in",
        "hunch",
        "episode",
        "blinks",
    }


def test_new_live_options_have_sensible_defaults():
    args = cli.build_parser().parse_args(["run"])
    assert (args.pose_every, args.width, args.height, args.fps) == (4, 640, 480, None)
    args = cli.build_parser().parse_args(
        ["run", "--pose-every", "4", "--width", "320", "--height", "240"]
    )
    assert (args.pose_every, args.width, args.height) == (4, 320, 240)


def test_pose_every_below_one_is_rejected(capsys):
    assert main(["run", "--pose-every", "0"]) == 2
    assert "--pose-every" in capsys.readouterr().err


def test_run_shows_where_the_cpu_time_goes(monkeypatch, capsys):
    from sitwell.resources import StageTimer

    source = ReplaySource(FIXTURES / "good.jsonl")
    source.timer = StageTimer()
    with source.timer.stage("face"):
        pass
    monkeypatch.setattr(cli, "open_live_source", lambda args: source)
    assert main(["run", "--seconds", "5"]) == 0
    out = capsys.readouterr().out
    assert "cost/frame" in out and "typical" in out and "first call" in out
    assert "face" in out and "other" in out and "total" in out
    assert "of one core" in out


# --- config, calibrate and posture ----------------------------------------------------------


def calibrated(tmp_path, name="b.json"):
    path = tmp_path / name
    assert main(["calibrate", "--from", str(FIXTURES / "good.jsonl"), "--baseline", str(path)]) == 0
    return path


def test_config_shows_defaults_when_there_is_no_file(capsys):
    assert main(["config"]) == 0
    out = capsys.readouterr().out
    assert "not found, so these are the defaults" in out
    assert "[posture]" in out and "bad_seconds = 20.0" in out


def test_config_shows_values_from_a_file(capsys, tmp_path):
    path = tmp_path / "mine.toml"
    path.write_text("[posture]\nbad_seconds = 45\n")
    assert main(["config", "--config", str(path)]) == 0
    out = capsys.readouterr().out
    assert "bad_seconds = 45.0" in out and "(found)" in out


def test_config_with_a_typo_fails_cleanly(capsys, tmp_path):
    path = tmp_path / "mine.toml"
    path.write_text("[posture]\nbad_secs = 45\n")
    assert main(["config", "--config", str(path)]) == 2
    assert "unknown posture setting" in capsys.readouterr().err


def test_calibrate_from_a_recording_saves_a_baseline(capsys, tmp_path):
    path = calibrated(tmp_path)
    out = capsys.readouterr().out
    assert "baseline saved to" in out and "neck ratio  0.87" in out
    assert posture.load_baseline(path).face_height == pytest.approx(0.26, abs=0.002)


def test_calibrate_seconds_overrides_the_window(tmp_path):
    path = tmp_path / "b.json"
    code = main(
        [
            "calibrate",
            "--from",
            str(FIXTURES / "good.jsonl"),
            "--baseline",
            str(path),
            "--seconds",
            "3",
        ]
    )
    assert code == 0
    assert posture.load_baseline(path).frames_total == 13


def test_calibrate_fails_cleanly_when_nobody_is_there(capsys, tmp_path):
    code = main(
        [
            "calibrate",
            "--from",
            str(FIXTURES / "absent.jsonl"),
            "--baseline",
            str(tmp_path / "b.json"),
        ]
    )
    assert code == 2
    assert "face was found in only" in capsys.readouterr().err
    assert not (tmp_path / "b.json").exists()


def test_calibrate_from_a_missing_file_fails_cleanly(capsys, tmp_path):
    code = main(
        [
            "calibrate",
            "--from",
            str(tmp_path / "nope.jsonl"),
            "--baseline",
            str(tmp_path / "b.json"),
        ]
    )
    assert code == 2
    assert "sitwell:" in capsys.readouterr().err


def test_live_calibration_uses_the_camera_source(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "open_live_source", lambda args: ReplaySource(FIXTURES / "good.jsonl"))
    path = tmp_path / "b.json"
    assert main(["calibrate", "--baseline", str(path)]) == 0
    assert "hold still" in capsys.readouterr().out
    assert path.exists()


def test_posture_replay_prints_events_and_a_summary(capsys, tmp_path):
    baseline = calibrated(tmp_path)
    capsys.readouterr()
    code = main(
        ["posture", "--baseline", str(baseline), "--replay", str(FIXTURES / "episode.jsonl")]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "RAISED  slouch" in out and "CLEARED slouch" in out
    assert "RAISED  too_close" in out and "CLEARED too_close" in out
    assert "events      raised: slouch 1, too_close 1" in out
    assert "neck" in out  # the status lines


def test_posture_follows_the_settings_file(capsys, tmp_path):
    baseline = calibrated(tmp_path)
    config = tmp_path / "patient.toml"
    config.write_text("[posture]\nbad_seconds = 100\n")
    capsys.readouterr()
    code = main(
        [
            "posture",
            "--baseline",
            str(baseline),
            "--config",
            str(config),
            "--replay",
            str(FIXTURES / "episode.jsonl"),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "RAISED" not in out and "events      raised: none" in out


def test_posture_without_a_baseline_says_to_calibrate(capsys, tmp_path):
    code = main(
        [
            "posture",
            "--baseline",
            str(tmp_path / "none.json"),
            "--replay",
            str(FIXTURES / "good.jsonl"),
        ]
    )
    assert code == 2
    assert "sitwell calibrate" in capsys.readouterr().err


def test_live_posture_reports_events_and_resources(monkeypatch, capsys, tmp_path):
    baseline = calibrated(tmp_path)
    capsys.readouterr()
    monkeypatch.setattr(
        cli, "open_live_source", lambda args: ReplaySource(FIXTURES / "episode.jsonl")
    )
    assert main(["posture", "--baseline", str(baseline)]) == 0
    out = capsys.readouterr().out
    assert "RAISED  slouch" in out
    assert "Average CPU" in out and "Peak RAM" in out


def test_posture_warns_when_the_baseline_has_no_shoulders(capsys, tmp_path):
    frames = []
    for obs in synthetic.generate("good", 30):
        points = obs.points.copy()
        points[N_FACE:] = np.nan
        frames.append(Observation(obs.t, points))
    face_only = tmp_path / "face_only.jsonl"
    recording.write_recording(face_only, frames)
    baseline = tmp_path / "b.json"
    assert main(["calibrate", "--from", str(face_only), "--baseline", str(baseline)]) == 0
    assert "slouch detection is off" in capsys.readouterr().out
    assert (
        main(["posture", "--baseline", str(baseline), "--replay", str(FIXTURES / "good.jsonl")])
        == 0
    )
    assert "slouch detection is off" in capsys.readouterr().out


# --- watch and blink counting ---------------------------------------------------------------


def test_replay_counts_blinks_in_a_fast_recording(capsys, tmp_path):
    path = tmp_path / "blinks.jsonl"
    assert main(["synth", "blinks", str(path)]) == 0
    assert main(["replay", str(path)]) == 0
    assert "blinks      10 in" in capsys.readouterr().out


def test_replay_says_when_a_recording_is_too_slow_for_blinks(capsys):
    main(["replay", str(FIXTURES / "good.jsonl")])
    assert "not countable" in capsys.readouterr().out


def test_watch_reports_posture_and_breaks(capsys, tmp_path):
    baseline = calibrated(tmp_path)
    capsys.readouterr()
    code = main(
        [
            "watch",
            "--baseline",
            str(baseline),
            "--break-every",
            "0.5",
            "--replay",
            str(FIXTURES / "episode.jsonl"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "RAISED  slouch" in out
    assert "DUE     break" in out
    assert "blinks measuring" in out and "break DUE" in out


def test_watch_without_blink_samples(monkeypatch, capsys, tmp_path):
    baseline = calibrated(tmp_path)
    seen = {}

    def fake_source(args):
        seen["fps"], seen["rate"] = args.fps, args.rate
        return ReplaySource(FIXTURES / "good.jsonl")

    monkeypatch.setattr(cli, "open_live_source", fake_source)
    assert main(["watch", "--baseline", str(baseline), "--no-blink"]) == 0
    assert seen == {"fps": 2.0, "rate": None}
    assert "blinks off" in capsys.readouterr().out


def test_watch_samples_fast_in_bursts(monkeypatch, tmp_path):
    baseline = calibrated(tmp_path)
    seen = {}

    def fake_source(args):
        seen["rate"] = args.rate
        return ReplaySource(FIXTURES / "good.jsonl")

    monkeypatch.setattr(cli, "open_live_source", fake_source)
    assert main(["watch", "--baseline", str(baseline)]) == 0
    assert seen["rate"](0.0) == 2.0 and seen["rate"](55.0) == 12.0


# --- the background app and its controls ----------------------------------------------------


class Notes:
    """Stands in for the desktop notifier."""

    sent: list = []

    def __init__(self, on_action=None):
        pass

    def send(self, title, body, actions=None):
        Notes.sent.append((title, body))

    def show_sticky(self, title, body, actions=None):
        Notes.sent.append((title, body))

    def dismiss(self, title, body):
        Notes.sent.append((title, body))


@pytest.fixture
def notes(monkeypatch):
    Notes.sent = []
    monkeypatch.setattr(cli, "DesktopNotifier", Notes)
    return Notes.sent


class LiveCamera:
    """A camera that shows good posture in real time."""

    timer = None

    def __init__(self, on_grab=lambda count: None):
        self.points = synthetic.generate("good", 1)[0].points
        self.start, self.count, self.closed = time.monotonic(), 0, False
        self.on_grab = on_grab

    def open(self):
        pass

    def release(self):
        pass

    def close(self):
        self.closed = True

    def grab(self):
        self.count += 1
        self.on_grab(self.count)
        return Observation(time.monotonic() - self.start, self.points)


@pytest.mark.parametrize("command", ["pause", "resume", "snooze", "quit", "status"])
def test_controls_say_when_nothing_is_running(command, capsys, notes):
    assert main([command, "--notify"]) == 1
    assert "not running" in capsys.readouterr().out
    assert notes == [("Sitwell", "Sitwell is not running")]


def test_daemon_that_cannot_start_says_so_on_screen(notes):
    assert main(["daemon"]) == 2  # no baseline yet
    assert notes[0][0] == "Sitwell could not start"
    assert "sitwell calibrate" in notes[0][1]


def test_daemon_stops_cleanly_on_sigterm(monkeypatch, tmp_path, notes):
    baseline = calibrated(tmp_path)
    camera = LiveCamera(lambda n: signal.raise_signal(signal.SIGTERM) if n == 3 else None)
    monkeypatch.setattr(cli, "open_live_source", lambda args: camera)
    before = signal.getsignal(signal.SIGTERM)
    assert main(["daemon", "--baseline", str(baseline), "--no-blink"]) == 0
    assert camera.closed
    assert signal.getsignal(signal.SIGTERM) == before
    log = (tmp_path / "xdg-state" / "sitwell" / "sitwell.log").read_text()
    assert "stopped" in log and "Peak RAM" in log


def test_the_controls_reach_a_running_daemon(monkeypatch, tmp_path, notes):
    baseline = calibrated(tmp_path)
    monkeypatch.setattr(cli, "open_live_source", lambda args: LiveCamera())
    replies = []

    def operator():
        for command in ("status", "pause", "status", "resume", "snooze 5", "quit"):
            for _ in range(100):  # wait for the app to start listening
                try:
                    replies.append(cli.send_command(command))
                    break
                except cli.NotRunning:
                    time.sleep(0.05)

    thread = threading.Thread(target=operator)
    thread.start()
    # --seconds is a safety net so a failure cannot leave the test hanging
    assert main(["daemon", "--baseline", str(baseline), "--no-blink", "--seconds", "20"]) == 0
    thread.join(5)
    assert replies[0].startswith("state: watching") and "Average CPU" in replies[0]
    assert "camera is off" in replies[1]
    assert replies[2].startswith("state: paused")
    assert replies[3:5] == ["Watching", "No notifications for 5 minutes"]
    assert replies[5].startswith("Sitwell stopped") and "Peak RAM" in replies[5]


def test_install_launchers_adds_and_removes_menu_entries(capsys, tmp_path):
    folder = tmp_path / "xdg-data" / "applications"
    assert main(["install-launchers"]) == 0
    assert (folder / "sitwell-start.desktop").exists()
    assert main(["install-launchers", "--remove"]) == 0
    assert list(folder.iterdir()) == []
