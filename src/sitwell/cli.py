"""Command line entry point."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from sitwell import __version__, doctor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sitwell", description="Local webcam posture and eye-strain companion."
    )
    parser.add_argument("--version", action="version", version=f"sitwell {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("doctor", help="check that this machine can run Sitwell")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return doctor.main()
    parser.print_help()
    return 0
