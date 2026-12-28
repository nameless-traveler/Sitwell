"""How `sitwell pause` and friends talk to the running app: a private Unix socket."""

from __future__ import annotations

import os
import socket
import threading
from collections.abc import Callable
from pathlib import Path


class NotRunning(RuntimeError):
    """No Sitwell app is listening."""


class AlreadyRunning(RuntimeError):
    """A Sitwell app is already listening."""


def socket_path() -> Path:
    override = os.environ.get("SITWELL_SOCKET")
    if override:
        return Path(override)
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime) / "sitwell.sock"
    return Path(f"/tmp/sitwell-{os.getuid()}.sock")


def _read_all(connection: socket.socket) -> str:
    chunks = []
    while chunk := connection.recv(4096):
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", "replace")


def send_command(command: str, path: Path | None = None, timeout: float = 8.0) -> str:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        try:
            client.connect(str(path or socket_path()))
        except OSError as exc:
            raise NotRunning("Sitwell is not running") from exc
        client.sendall(command.encode("utf-8"))
        client.shutdown(socket.SHUT_WR)
        return _read_all(client)


class ControlServer:
    """Accepts one command per connection and replies with what `handle` returns."""

    def __init__(self, handle: Callable[[str], str], path: Path | None = None) -> None:
        self.path = path or socket_path()
        self._handle = handle
        self._stopped = threading.Event()
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.path.exists():
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                try:
                    probe.connect(str(self.path))
                except OSError:
                    self.path.unlink()  # left behind by a crash
                else:
                    raise AlreadyRunning("Sitwell is already running")
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.path))
        os.chmod(self.path, 0o600)  # only you can control it
        server.listen()
        server.settimeout(0.5)
        self._server = server
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stopped.is_set():
            try:
                connection, _ = self._server.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with connection:
                connection.settimeout(2.0)
                try:
                    command = _read_all(connection).strip()
                    if command:  # an empty one is another instance probing us
                        connection.sendall(self._handle(command).encode("utf-8"))
                except OSError:
                    pass

    def stop(self) -> None:
        self._stopped.set()
        if self._thread is not None:
            self._thread.join(timeout=15)
        if self._server is not None:
            self._server.close()
            self.path.unlink(missing_ok=True)
            self._server = None
