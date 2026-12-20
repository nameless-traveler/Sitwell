from pathlib import Path

import pytest

from sitwell import __version__, cli, recording, synthetic
from sitwell.cli import main
from sitwell.sources import ReplaySource

FIXTURES = Path(__file__).parent / "fixtures"


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help_and_succeeds(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    for command in ("doctor", "run", "record", "replay", "synth"):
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
    assert set(synthetic.KINDS) == {"good", "slouch", "absent"}


def test_new_live_options_have_sensible_defaults():
    args = cli.build_parser().parse_args(["run"])
    assert (args.pose_every, args.width, args.height, args.fps) == (4, 640, 480, 4.0)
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
