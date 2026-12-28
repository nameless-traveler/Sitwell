import os
import socket
import tempfile
from pathlib import Path

import pytest

from sitwell.control import AlreadyRunning, ControlServer, NotRunning, send_command, socket_path


@pytest.fixture
def path():
    with tempfile.TemporaryDirectory(prefix="sw") as folder:  # socket paths must be short
        yield Path(folder) / "s"


def test_nothing_listening_means_not_running(path):
    with pytest.raises(NotRunning):
        send_command("status", path)


def test_a_command_gets_the_reply_and_the_socket_is_private(path):
    server = ControlServer(lambda command: f"got {command}", path)
    server.start()
    try:
        assert send_command("pause", path) == "got pause"
        assert os.stat(path).st_mode & 0o777 == 0o600
    finally:
        server.stop()
    assert not path.exists()


def test_a_second_copy_is_refused_and_does_not_disturb_the_first(path):
    first = ControlServer(lambda command: "first", path)
    first.start()
    try:
        second = ControlServer(lambda command: "second", path)
        with pytest.raises(AlreadyRunning):
            second.start()
        second.stop()
        assert send_command("status", path) == "first"
    finally:
        first.stop()


def test_a_socket_left_by_a_crash_is_replaced(path):
    dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    dead.bind(str(path))
    dead.close()
    server = ControlServer(lambda command: "alive", path)
    server.start()
    try:
        assert send_command("status", path) == "alive"
    finally:
        server.stop()


def test_socket_location(monkeypatch):
    monkeypatch.setenv("SITWELL_SOCKET", "/tmp/x.sock")
    assert socket_path() == Path("/tmp/x.sock")
    monkeypatch.delenv("SITWELL_SOCKET")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    assert socket_path() == Path("/run/user/1000/sitwell.sock")
