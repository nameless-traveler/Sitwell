"""Command line entry point."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from sitwell import __version__, desktop, doctor, models, paths, synthetic
from sitwell.config import (
    BlinkConfig,
    BreakConfig,
    ConfigError,
    default_config_path,
    load_config,
    to_toml,
)
from sitwell.control import AlreadyRunning, ControlServer, NotRunning, send_command
from sitwell.daemon import Daemon, Requests
from sitwell.events import Event, describe
from sitwell.eyes import BlinkTracker, sampling_rate
from sitwell.keypoints import Observation
from sitwell.models import ModelError
from sitwell.notify import DesktopNotifier
from sitwell.nudger import Nudger
from sitwell.posture import (
    CalibrationError,
    PostureMonitor,
    baseline_path,
    calibrate,
    load_baseline,
    save_baseline,
)
from sitwell.recording import observation_digest, read_recording, write_recording
from sitwell.resources import ResourceMeter, ResourceReport, StageTimer
from sitwell.sources import CameraError, CameraSource, ReplaySource
from sitwell.watcher import Watcher

HEARTBEAT_SECONDS = 5.0
DEFAULT_FPS = 4.0


class CliError(Exception):
    """A problem the user can fix; shown as one line, without a traceback."""


@dataclass
class Tally:
    frames: int = 0
    face_frames: int = 0
    pose_frames: int = 0
    duration: float = 0.0

    def percent(self, count: int) -> int:
        return round(100 * count / self.frames) if self.frames else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sitwell", description="Local webcam posture and eye-strain companion."
    )
    parser.add_argument("--version", action="version", version=f"sitwell {__version__}")
    sub = parser.add_subparsers(dest="command")

    doctor_cmd = sub.add_parser("doctor", help="check that this machine can run Sitwell")
    doctor_cmd.add_argument("--models-dir", type=Path, help="where the model files live")

    live = argparse.ArgumentParser(add_help=False)
    live.add_argument(
        "--device", default="/dev/video0", help="camera device (default: %(default)s)"
    )
    live.add_argument("--fps", type=float, help="frames per second (default: 4; watch: 2)")
    live.add_argument("--seconds", type=float, help="stop after this long (default: until Ctrl-C)")
    live.add_argument("--no-pose", action="store_true", help="face landmarks only (cheaper)")
    live.add_argument(
        "--pose-every",
        type=int,
        default=4,
        metavar="N",
        help="run the pose model on every Nth frame, reusing the last result between (default: 4)",
    )
    live.add_argument("--width", type=int, default=640, help="camera width (default: 640)")
    live.add_argument("--height", type=int, default=480, help="camera height (default: 480)")
    live.add_argument("--models-dir", type=Path, help="where the model files live")

    sub.add_parser("run", parents=[live], help="run the live camera loop and report CPU and RAM")
    record = sub.add_parser(
        "record", parents=[live], help="record landmarks (not images) to a file"
    )
    record.add_argument("output", type=Path, help="file to write, e.g. recordings/good.jsonl")

    replay = sub.add_parser("replay", help="replay a recording and print a summary and digest")
    replay.add_argument("file", type=Path)

    synth = sub.add_parser("synth", help="write a synthetic recording (used as a test fixture)")
    synth.add_argument("kind", choices=synthetic.KINDS)
    synth.add_argument("output", type=Path)
    synth.add_argument("--seconds", type=float, help="length (default: 30, or 65 for the episode)")
    synth.add_argument("--fps", type=float, help="default: 4, or 12 for blinks")
    config_opt = argparse.ArgumentParser(add_help=False)
    config_opt.add_argument("--config", type=Path, help="settings file (TOML)")
    baseline_opt = argparse.ArgumentParser(add_help=False)
    baseline_opt.add_argument("--baseline", type=Path, help="where your calibration is kept")

    sub.add_parser("config", parents=[config_opt], help="show the effective settings")

    calibrate_cmd = sub.add_parser(
        "calibrate",
        parents=[live, config_opt, baseline_opt],
        help="sit well and hold still to record your personal baseline",
    )
    calibrate_cmd.add_argument(
        "--from", dest="from_file", type=Path, help="calibrate from a recording, not the camera"
    )

    posture_cmd = sub.add_parser(
        "posture",
        parents=[live, config_opt, baseline_opt],
        help="watch your posture and print events as they are raised and cleared",
    )
    posture_cmd.add_argument("--replay", type=Path, help="use a recording instead of the camera")

    watch_cmd = sub.add_parser(
        "watch",
        parents=[live, config_opt, baseline_opt],
        help="posture, blink rate and 20-20-20 breaks together",
    )
    watch_cmd.add_argument("--replay", type=Path, help="use a recording instead of the camera")
    watch_cmd.add_argument("--break-every", type=float, metavar="MINUTES", help="for testing")
    watch_cmd.add_argument("--no-blink", action="store_true", help="skip the fast blink samples")

    daemon_cmd = sub.add_parser(
        "daemon",
        parents=[live, config_opt, baseline_opt],
        help="run in the background with desktop notifications and controls",
    )
    daemon_cmd.add_argument("--break-every", type=float, metavar="MINUTES", help="for testing")
    daemon_cmd.add_argument("--no-blink", action="store_true", help="skip the fast blink samples")

    notify_opt = argparse.ArgumentParser(add_help=False)
    notify_opt.add_argument("--notify", action="store_true", help="also show the answer on screen")
    for name, help_text in (
        ("pause", "stop watching and turn the camera off"),
        ("resume", "start watching again, and end any snooze"),
        ("quit", "stop the background app"),
        ("status", "what the background app is doing, and what it costs"),
    ):
        sub.add_parser(name, parents=[notify_opt], help=help_text)
    snooze_cmd = sub.add_parser(
        "snooze", parents=[notify_opt], help="keep watching but show no notifications for a while"
    )
    snooze_cmd.add_argument("minutes", nargs="?", type=float)

    launchers = sub.add_parser("install-launchers", help="add Sitwell to the applications menu")
    launchers.add_argument("--remove", action="store_true", help="take the menu entries away")
    return parser


def open_live_source(args: argparse.Namespace) -> CameraSource:
    """Check the model files, load MediaPipe and open the camera, or fail with a clear message."""
    from sitwell.detector import MediaPipeDetector

    if args.pose_every < 1:
        raise CliError("--pose-every must be at least 1")

    models_dir = args.models_dir or models.default_models_dir()
    statuses = models.check_models(models_dir, models.required_specs(use_pose=not args.no_pose))
    if not all(status.ok for status in statuses):
        raise ModelError(models.problem_text(statuses))

    def _stop(signum: int, frame: object) -> None:
        raise KeyboardInterrupt  # lets `kill` stop a run cleanly and release the camera

    signal.signal(signal.SIGTERM, _stop)

    timer = StageTimer()
    detector = MediaPipeDetector.from_models(
        models_dir, use_pose=not args.no_pose, pose_every=args.pose_every, timer=timer
    )
    source = CameraSource(
        detector,
        device=args.device,
        fps=args.fps or DEFAULT_FPS,
        size=(args.width, args.height),
        timer=timer,
        rate=getattr(args, "rate", None),
    )
    try:
        source.open()
    except CameraError:
        detector.close()
        raise
    return source


def _drive(
    source,
    seconds: float | None,
    collected: list | None = None,
    on_observation: Callable[[Observation], None] | None = None,
    heartbeat: Callable[[Observation, Tally], str] | None = None,
) -> Tally:
    """Pull observations until `seconds` have passed or Ctrl-C, printing a line every 5 s."""
    tally = Tally()
    last_beat = 0.0
    try:
        for obs in source:
            tally.frames += 1
            tally.face_frames += obs.face_found
            tally.pose_frames += obs.pose_found
            tally.duration = obs.t
            if collected is not None:
                collected.append(obs)
            if on_observation is not None:
                on_observation(obs)
            if obs.t - last_beat >= HEARTBEAT_SECONDS:
                last_beat = obs.t
                print(
                    heartbeat(obs, tally) if heartbeat else _basic_heartbeat(obs, tally), flush=True
                )
            if seconds is not None and obs.t >= seconds:
                break
    except KeyboardInterrupt:
        print("\nstopping...")
    return tally


def _basic_heartbeat(obs: Observation, tally: Tally) -> str:
    fps = tally.frames / obs.t if obs.t > 0 else 0.0
    face = "yes" if obs.face_found else "no"
    pose = "yes" if obs.pose_found else "no"
    return f"[{obs.t:6.1f}s] face {face} | pose {pose} | {fps:.1f} fps"


def _replay_source(path: Path) -> ReplaySource:
    try:
        return ReplaySource(path)
    except (OSError, ValueError) as exc:
        raise CliError(str(exc)) from exc


def _format_ms(values: dict[str, float]) -> str:
    return " | ".join(f"{name} {ms:.1f}" for name, ms in values.items())


def _print_summary(
    tally: Tally, report: ResourceReport | None = None, timer: StageTimer | None = None
) -> None:
    fps = tally.frames / tally.duration if tally.duration > 0 else 0.0
    print(f"frames      {tally.frames} in {tally.duration:.1f} s ({fps:.1f} fps)")
    print(f"face found  {tally.percent(tally.face_frames)}%")
    print(f"pose found  {tally.percent(tally.pose_frames)}%")
    if report is not None:
        print(report.format())
        if timer is not None and tally.frames:
            per_frame = timer.breakdown_ms(tally.frames, report.cpu_seconds)
            print(f"cost/frame  CPU ms (mean): {_format_ms(per_frame)}")
            print(f"typical     CPU ms per call (median): {_format_ms(timer.median_ms())}")
            print(f"first call  CPU ms: {_format_ms(timer.first_ms())}")


def cmd_doctor(args: argparse.Namespace) -> int:
    return doctor.main(args.models_dir)


def cmd_run(args: argparse.Namespace) -> int:
    with open_live_source(args) as source:
        meter = ResourceMeter()
        meter.start()  # starts after the models are loaded, so start-up cost is not averaged in
        tally = _drive(source, args.seconds)
        report = meter.stop()
        timer = getattr(source, "timer", None)
    _print_summary(tally, report, timer)
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    collected: list = []
    with open_live_source(args) as source:
        meter = ResourceMeter()
        meter.start()
        tally = _drive(source, args.seconds, collected)
        report = meter.stop()
        timer = getattr(source, "timer", None)
    meta = {
        "source": "camera",
        "device": args.device,
        "fps": args.fps or DEFAULT_FPS,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    write_recording(args.output, collected, meta)
    print(f"wrote {args.output} (landmarks only, no images)")
    _print_summary(tally, report, timer)
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    try:
        recording = read_recording(args.file)
    except (OSError, ValueError) as exc:
        raise CliError(str(exc)) from exc
    tally = Tally()
    for obs in recording.observations:
        tally.frames += 1
        tally.face_frames += obs.face_found
        tally.pose_frames += obs.pose_found
        tally.duration = obs.t
    print(f"file        {args.file}")
    _print_summary(tally)
    blinks = BlinkTracker(BlinkConfig(), BreakConfig().turned_away)
    for obs in recording.observations:
        blinks.update(obs)
    if blinks.watched_seconds:
        print(f"blinks      {blinks.count} in {blinks.watched_seconds:.1f} s of fast frames")
    else:
        print("blinks      not countable (needs a recording at 7 fps or more)")
    print(f"digest      {observation_digest(recording.observations)}")
    return 0


def cmd_synth(args: argparse.Namespace) -> int:
    fps = args.fps or synthetic.DEFAULT_FPS.get(args.kind, DEFAULT_FPS)
    meta = {"source": "synthetic", "kind": args.kind, "fps": fps}
    frames = synthetic.generate(args.kind, args.seconds, fps)
    write_recording(args.output, frames, meta)
    print(f"wrote {args.output} ({len(frames)} frames)")
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    path = args.config or default_config_path()
    status = "found" if path.is_file() else "not found, so these are the defaults"
    print(f"# settings file: {path} ({status})")
    print(to_toml(config), end="")
    return 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    seconds = args.seconds or config.posture.calibration_seconds
    settings = replace(config.posture, calibration_seconds=seconds)
    if args.from_file:
        source = _replay_source(args.from_file)
    else:
        print(f"Sit the way you want to sit and hold still for {seconds:g} seconds...", flush=True)
        source = open_live_source(args)
    with source:
        try:
            baseline = calibrate(source, settings)
        except KeyboardInterrupt as exc:
            raise CliError("calibration cancelled") from exc
    baseline = replace(baseline, created=datetime.now(UTC).isoformat(timespec="seconds"))
    path = args.baseline or baseline_path()
    save_baseline(path, baseline)
    print(f"baseline saved to {path}")
    print(
        f"face size   {baseline.face_width:.3f} x {baseline.face_height:.3f} "
        "(width x height, as a fraction of the image)"
    )
    if baseline.neck_ratio is None:
        print("neck ratio  not measured: shoulders were not visible, so slouch detection is off")
    else:
        print(
            f"neck ratio  {baseline.neck_ratio:.3f} "
            "(face centre to shoulder line, in shoulder widths)"
        )
    print(f"frames used {baseline.frames_used} of {baseline.frames_total}")
    return 0


def _monitor(
    args: argparse.Namespace,
    update: Callable[[Observation], list[Event]],
    status: Callable[[float], str],
) -> int:
    """Feed observations to the monitors, print their events, then summarize the run."""
    replaying = args.replay is not None
    source = _replay_source(args.replay) if replaying else open_live_source(args)
    events = []

    def on_observation(obs: Observation) -> None:
        for event in update(obs):
            events.append(event)
            print(f"[{event.t:6.1f}s] {describe(event)}", flush=True)

    with source:
        meter = ResourceMeter()
        meter.start()
        tally = _drive(
            source,
            args.seconds,
            on_observation=on_observation,
            heartbeat=lambda obs, _tally: status(obs.t),
        )
        report = None if replaying else meter.stop()
        timer = getattr(source, "timer", None)
    raised = Counter(event.detector for event in events if event.active)
    summary = ", ".join(f"{name} {count}" for name, count in raised.items()) or "none"
    print(f"events      raised: {summary}")
    _print_summary(tally, report, timer)
    return 0


def _load_posture(args: argparse.Namespace):
    config = load_config(args.config)
    baseline = load_baseline(args.baseline or baseline_path())
    monitor = PostureMonitor(baseline, config.posture)
    print(monitor.limits_line(config.posture))
    if baseline.neck_ratio is None:
        print("note: no shoulders were visible at calibration, so slouch detection is off")
    return config, baseline, monitor


def cmd_posture(args: argparse.Namespace) -> int:
    _, _, monitor = _load_posture(args)
    return _monitor(args, monitor.update, monitor.status_line)


def _with_break_every(config, minutes: float | None):
    if minutes is None:
        return config
    return replace(config, breaks=replace(config.breaks, break_every_minutes=minutes))


def _plan_sampling(args: argparse.Namespace, config, baseline) -> None:
    """Choose the frame rate, with fast bursts for blinks, and say what will happen."""
    args.fps = args.fps or config.watch.watch_fps
    args.rate = None
    if not args.no_blink:
        args.rate = sampling_rate(args.fps, config.blink)
        if baseline.eye_ratio is None:
            print("note: run `sitwell calibrate` again for more accurate blink counting")
        print(
            f"blink       sampled for {config.blink.sample_seconds:g} s every "
            f"{config.blink.sample_every_seconds:g} s | warn below "
            f"{config.blink.low_blinks_per_minute:g} per minute"
        )
    print(
        f"breaks      due after {config.breaks.break_every_minutes:g} min at the screen | "
        f"look away {config.breaks.break_away_seconds:g} s to reset"
    )


def cmd_watch(args: argparse.Namespace) -> int:
    config, baseline, _ = _load_posture(args)
    config = _with_break_every(config, args.break_every)
    watcher = Watcher(baseline, config, blink=not args.no_blink)
    _plan_sampling(args, config, baseline)
    return _monitor(args, watcher.update, watcher.status)


def _setup_logging() -> Path:
    path = paths.state_dir() / "sitwell.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(message)s")
    handlers = [RotatingFileHandler(path, maxBytes=200_000, backupCount=1), logging.StreamHandler()]
    for handler in handlers:
        handler.setFormatter(formatter)
    log = logging.getLogger("sitwell")
    log.setLevel(logging.INFO)
    for old in log.handlers:
        old.close()
    log.handlers = handlers
    return path


def cmd_daemon(args: argparse.Namespace) -> int:
    log_path = _setup_logging()
    log = logging.getLogger("sitwell")
    requests = Requests()
    notifier = DesktopNotifier(on_action=requests.put)
    server = ControlServer(requests.ask)
    try:
        server.start()  # first, so a second copy is refused before it touches the camera
        config, baseline, _ = _load_posture(args)
        config = _with_break_every(config, args.break_every)
        _plan_sampling(args, config, baseline)
        source = open_live_source(args)
    except (
        AlreadyRunning,
        CalibrationError,
        CameraError,
        CliError,
        ConfigError,
        ModelError,
        OSError,
    ) as exc:
        server.stop()
        log.error("could not start: %s", exc)
        notifier.send("Sitwell could not start", str(exc).splitlines()[0])
        return 2

    previous = {
        number: signal.signal(number, lambda *_: requests.put("quit"))
        for number in (signal.SIGINT, signal.SIGTERM)
    }
    daemon = Daemon(
        source,
        Watcher(baseline, config, blink=not args.no_blink),
        Nudger(config.nudge),
        notifier,
        requests,
        rate=args.rate or (lambda _t: args.fps),
        config=config.nudge,
    )
    stop_later = None
    if args.seconds:
        stop_later = threading.Timer(args.seconds, requests.put, args=("quit",))
        stop_later.daemon = True
        stop_later.start()
    log.info("started (log file: %s)", log_path)
    notifier.send("Sitwell is watching", "Pause or quit it from the applications menu.")
    try:
        daemon.run()
    finally:
        if stop_later is not None:
            stop_later.cancel()
        server.stop()
        source.close()
        for number, handler in previous.items():
            signal.signal(number, handler)
    log.info("stopped\n%s", daemon.meter.report())
    return 0


def cmd_control(args: argparse.Namespace) -> int:
    command = args.command
    if command == "snooze" and args.minutes is not None:
        command = f"snooze {args.minutes:g}"
    try:
        reply, code = send_command(command), 0
    except NotRunning as exc:
        reply, code = str(exc), 1
    except OSError as exc:
        reply, code = f"Sitwell did not answer: {exc}", 1
    print(reply)
    if args.notify:
        DesktopNotifier().send("Sitwell", reply)
    return code


def cmd_install_launchers(args: argparse.Namespace) -> int:
    directory = desktop.applications_dir()
    if args.remove:
        removed = desktop.remove(directory)
        print(f"removed {len(removed)} menu entries from {directory}")
        return 0
    for path in desktop.install(sys.executable, directory):
        print(f"wrote {path}")
    print("Find them in the applications menu under Accessories, or search for Sitwell.")
    return 0


HANDLERS = {
    "config": cmd_config,
    "calibrate": cmd_calibrate,
    "posture": cmd_posture,
    "watch": cmd_watch,
    "daemon": cmd_daemon,
    "pause": cmd_control,
    "resume": cmd_control,
    "snooze": cmd_control,
    "quit": cmd_control,
    "status": cmd_control,
    "install-launchers": cmd_install_launchers,
    "doctor": cmd_doctor,
    "run": cmd_run,
    "record": cmd_record,
    "replay": cmd_replay,
    "synth": cmd_synth,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = HANDLERS.get(args.command)
    if handler is None:
        parser.print_help()
        return 0
    try:
        return handler(args)
    except (ModelError, CameraError, CliError, ConfigError, CalibrationError) as exc:
        print(f"sitwell: {exc}", file=sys.stderr)
        return 2
