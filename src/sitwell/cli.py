"""Command line entry point."""

from __future__ import annotations

import argparse
import signal
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sitwell import __version__, doctor, models, synthetic
from sitwell.models import ModelError
from sitwell.recording import observation_digest, read_recording, write_recording
from sitwell.resources import ResourceMeter, ResourceReport, StageTimer
from sitwell.sources import CameraError, CameraSource

HEARTBEAT_SECONDS = 5.0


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
    live.add_argument("--fps", type=float, default=4.0, help="frames per second (default: 4)")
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
    synth.add_argument("--seconds", type=float, default=30.0)
    synth.add_argument("--fps", type=float, default=4.0)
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
        detector, device=args.device, fps=args.fps, size=(args.width, args.height), timer=timer
    )
    try:
        source.open()
    except CameraError:
        detector.close()
        raise
    return source


def _drive(source, seconds: float | None, collected: list | None = None) -> Tally:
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
            if obs.t - last_beat >= HEARTBEAT_SECONDS:
                last_beat = obs.t
                fps = tally.frames / obs.t if obs.t > 0 else 0.0
                face = "yes" if obs.face_found else "no"
                pose = "yes" if obs.pose_found else "no"
                print(f"[{obs.t:6.1f}s] face {face} | pose {pose} | {fps:.1f} fps", flush=True)
            if seconds is not None and obs.t >= seconds:
                break
    except KeyboardInterrupt:
        print("\nstopping...")
    return tally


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
        "fps": args.fps,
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
    print(f"digest      {observation_digest(recording.observations)}")
    return 0


def cmd_synth(args: argparse.Namespace) -> int:
    meta = {"source": "synthetic", "kind": args.kind, "fps": args.fps}
    frames = synthetic.generate(args.kind, args.seconds, args.fps)
    write_recording(args.output, frames, meta)
    print(f"wrote {args.output} ({len(frames)} frames)")
    return 0


HANDLERS = {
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
    except (ModelError, CameraError, CliError) as exc:
        print(f"sitwell: {exc}", file=sys.stderr)
        return 2
