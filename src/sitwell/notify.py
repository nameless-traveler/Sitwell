"""Desktop notifications through `notify-send`.

`send` shows an ordinary notification. `show_sticky` shows the one that stays on screen until it
is dismissed: showing it again updates it in place, and `dismiss` replaces it with a short note.
"""

from __future__ import annotations

import logging
import subprocess
import threading
from collections.abc import Callable

log = logging.getLogger("sitwell")


class DesktopNotifier:
    def __init__(
        self,
        on_action: Callable[[str], None] | None = None,
        program: str = "notify-send",
        popen: Callable = subprocess.Popen,
        line_buffer: tuple[str, ...] = ("stdbuf", "-oL"),
    ) -> None:
        self._on_action = on_action
        self._program = program
        self._popen = popen
        # notify-send holds its output back while it waits for a click; this makes it send the
        # notification's id straight away.
        self._line_buffer = line_buffer
        self._lock = threading.Lock()
        self._sticky = None  # the notify-send process waiting on the notification that stays
        self._sticky_id: str | None = None

    def _command(self, title: str, body: str, *options: str, actions=None) -> list[str]:
        command = [self._program, "--app-name=Sitwell", *options, title, body]
        for key, label in (actions or {}).items():
            command += ["--action", f"{key}={label}"]
        return command

    def _start(self, command: list[str], output: int):
        try:
            return self._popen(command, stdout=output, stderr=subprocess.DEVNULL, text=True)
        except OSError as exc:
            log.warning("could not show a notification: %s", exc)
            return None

    def send(self, title: str, body: str, actions: dict[str, str] | None = None) -> None:
        output = subprocess.PIPE if actions else subprocess.DEVNULL
        process = self._start(self._command(title, body, actions=actions), output)
        if process is not None and actions:  # it stays until closed, then prints the choice
            threading.Thread(target=self._wait, args=(process, title, body), daemon=True).start()

    def _wait(self, process, title: str, body: str) -> None:
        output, _ = process.communicate()
        if process.returncode != 0:  # action buttons not supported: show it without them
            self.send(title, body)
            return
        choice = (output or "").strip()
        if choice and self._on_action is not None:
            self._on_action(choice)

    # --- the notification that stays ------------------------------------------------------

    def show_sticky(self, title: str, body: str, actions: dict[str, str] | None = None) -> None:
        options = ["--urgency=critical", "--print-id"]  # critical ones do not time out
        if self._sticky_id:
            options.append(f"--replace-id={self._sticky_id}")
        command = self._command(title, body, *options, actions=actions)
        self._stop_waiting()  # only one process may wait, or a click would count twice
        process = self._start([*self._line_buffer, *command], subprocess.PIPE)
        if process is None:
            return
        with self._lock:
            self._sticky = process
        got_id = threading.Event()
        threading.Thread(target=self._watch_sticky, args=(process, got_id), daemon=True).start()
        got_id.wait(1.0)

    def _watch_sticky(self, process, got_id: threading.Event) -> None:
        ident = process.stdout.readline().strip()
        with self._lock:
            if process is self._sticky and ident.isdigit():
                self._sticky_id = ident
        got_id.set()
        choice = process.stdout.read().strip()
        process.wait()
        with self._lock:
            if process is not self._sticky:  # we replaced or dismissed it ourselves
                return
            self._sticky = self._sticky_id = None  # closed by you
        if choice and self._on_action is not None:
            self._on_action(choice.splitlines()[0])

    def _stop_waiting(self) -> None:
        with self._lock:
            process, self._sticky = self._sticky, None
        if process is not None:
            process.terminate()  # the notification itself stays on screen

    def dismiss(self, title: str, body: str) -> None:
        """Replace the notification that stays with one that disappears after 3 seconds."""
        ident = self._sticky_id
        self._stop_waiting()
        self._sticky_id = None
        if ident is None:
            return
        command = self._command(title, body, f"--replace-id={ident}", "--expire-time=3000")
        self._start(command, subprocess.DEVNULL)
