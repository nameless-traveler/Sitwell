import pytest

from sitwell import __version__
from sitwell.cli import main


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help_and_succeeds(capsys):
    assert main([]) == 0
    assert "doctor" in capsys.readouterr().out


def test_doctor_command_reports_environment(capsys):
    code = main(["doctor"])
    out = capsys.readouterr().out
    assert "mediapipe" in out
    assert "session" in out
    assert code == 0
