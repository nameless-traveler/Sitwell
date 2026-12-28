"""Menu entries, so Sitwell can be started and controlled without a terminal."""

from __future__ import annotations

from pathlib import Path

from sitwell import paths

# file suffix, menu name, command line arguments, icon from the desktop theme
ENTRIES = (
    ("start", "Sitwell: Start", "daemon", "camera-web"),
    ("pause", "Sitwell: Pause", "pause --notify", "media-playback-pause"),
    ("resume", "Sitwell: Resume", "resume --notify", "media-playback-start"),
    ("snooze", "Sitwell: Snooze", "snooze --notify", "appointment-soon"),
    ("status", "Sitwell: Status", "status --notify", "dialog-information"),
    ("quit", "Sitwell: Quit", "quit --notify", "application-exit"),
)


def applications_dir() -> Path:
    return paths.data_dir().parent / "applications"


def _entry(name: str, python: str, arguments: str, icon: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={name}\n"
        f'Exec="{python}" -m sitwell {arguments}\n'
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
    )


def install(python: str, directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for suffix, name, arguments, icon in ENTRIES:
        path = directory / f"sitwell-{suffix}.desktop"
        path.write_text(_entry(name, python, arguments, icon), encoding="utf-8")
        written.append(path)
    return written


def remove(directory: Path) -> list[Path]:
    removed = []
    for suffix, *_ in ENTRIES:
        path = directory / f"sitwell-{suffix}.desktop"
        if path.exists():
            path.unlink()
            removed.append(path)
    return removed
