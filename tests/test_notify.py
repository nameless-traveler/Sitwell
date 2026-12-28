import queue
import subprocess
import threading
import time

from sitwell.notify import DesktopNotifier


class Process:
    def __init__(self, output="", returncode=0):
        self.output, self.returncode = output, returncode

    def communicate(self):
        return self.output, None


def recorder(*results):
    calls, queue = [], list(results)

    def popen(command, **kwargs):
        calls.append((command, kwargs))
        return queue.pop(0) if queue else Process()

    return popen, calls


def test_a_plain_notification_does_not_wait():
    popen, calls = recorder()
    DesktopNotifier(popen=popen).send("Title", "Body")
    assert calls[0][0] == ["notify-send", "--app-name=Sitwell", "Title", "Body"]
    assert calls[0][1]["stdout"] == subprocess.DEVNULL


def test_the_clicked_button_is_passed_on():
    popen, calls = recorder(Process("pause\n"))
    chosen, done = [], threading.Event()
    notifier = DesktopNotifier(lambda key: (chosen.append(key), done.set()), popen=popen)
    notifier.send("T", "B", {"pause": "Pause"})
    assert done.wait(2)
    assert chosen == ["pause"]
    assert calls[0][0][-2:] == ["--action", "pause=Pause"]


def test_without_button_support_it_is_shown_plainly():
    popen, calls = recorder(Process(returncode=1))
    DesktopNotifier(popen=popen).send("T", "B", {"pause": "Pause"})
    deadline = time.monotonic() + 2
    while len(calls) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "--action" not in calls[1][0]


def test_a_missing_notify_send_is_not_fatal():
    def popen(command, **kwargs):
        raise FileNotFoundError("notify-send")

    DesktopNotifier(popen=popen).send("T", "B")


class Waiting:
    """A notify-send that has shown a notification and is waiting for it to close."""

    def __init__(self, ident):
        self.lines = queue.Queue()
        self.lines.put(f"{ident}\n")
        self.terminated = False
        self.stdout = self

    def readline(self):
        return self.lines.get(timeout=5)

    read = readline

    def click(self, action):
        self.lines.put(f"{action}\n")

    def terminate(self):
        self.terminated = True
        self.lines.put("")

    def wait(self):
        pass


def sticky_notifier(on_action=None):
    processes, commands = [], []

    def popen(command, **kwargs):
        commands.append(command)
        processes.append(Waiting(7))
        return processes[-1]

    return DesktopNotifier(on_action, popen=popen), commands, processes


def test_the_sticky_notification_does_not_time_out_and_reports_its_id_at_once():
    notifier, commands, _ = sticky_notifier()
    notifier.show_sticky("T", "B", {"pause": "Pause"})
    assert commands[0][:4] == ["stdbuf", "-oL", "notify-send", "--app-name=Sitwell"]
    assert "--urgency=critical" in commands[0] and "--print-id" in commands[0]


def test_showing_it_again_updates_it_and_only_one_process_waits():
    notifier, commands, processes = sticky_notifier()
    notifier.show_sticky("T", "B", {"pause": "Pause"})
    notifier.show_sticky("T2", "B2", {"pause": "Pause"})
    assert "--replace-id=7" in commands[1]
    assert processes[0].terminated and not processes[1].terminated


def test_dismissing_replaces_it_with_one_that_goes_away():
    notifier, commands, processes = sticky_notifier()
    notifier.dismiss("nothing", "on screen")
    assert commands == []
    notifier.show_sticky("T", "B")
    notifier.dismiss("Posture looks good", "Thanks")
    assert processes[0].terminated
    assert "--replace-id=7" in commands[1] and "--expire-time=3000" in commands[1]


def test_a_button_on_the_sticky_notification_is_passed_on_once():
    chosen, done = [], threading.Event()
    notifier, _, processes = sticky_notifier(lambda key: (chosen.append(key), done.set()))
    notifier.show_sticky("T", "B", {"pause": "Pause"})
    notifier.show_sticky("T2", "B2", {"pause": "Pause"})
    processes[1].click("pause")
    processes[1].lines.put("")
    assert done.wait(2)
    time.sleep(0.05)
    assert chosen == ["pause"]
