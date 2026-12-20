"""Environment report: can this machine run Sitwell?"""

from __future__ import annotations

import glob
import importlib
import os
import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from sitwell import models

# Import names probed by the doctor. Each must import cleanly for Sitwell to work.
PROBED_MODULES = ("mediapipe", "cv2", "numpy")


@dataclass(frozen=True)
class ModuleStatus:
    name: str
    version: str | None
    error: str | None

    @property
    def ok(self) -> bool:
        return self.error is None


def probe_module(name: str) -> ModuleStatus:
    """Import a module and report its version, or why the import failed."""
    try:
        module = importlib.import_module(name)
    except Exception as exc:  # any failure (missing system lib, ABI clash) means "not working"
        return ModuleStatus(name, None, f"{type(exc).__name__}: {exc}")
    return ModuleStatus(name, str(getattr(module, "__version__", "unknown")), None)


def camera_devices() -> list[str]:
    return sorted(glob.glob("/dev/video*"))


def session_info() -> dict[str, str]:
    """Which desktop session we are in (needed for notifications later)."""
    return {
        "session_type": os.environ.get("XDG_SESSION_TYPE", "unknown"),
        "desktop": os.environ.get("XDG_CURRENT_DESKTOP", "unknown"),
    }


def collect(models_dir: Path | None = None) -> dict:
    models_dir = models_dir or models.default_models_dir()
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "modules": [probe_module(name) for name in PROBED_MODULES],
        "cameras": camera_devices(),
        "session": session_info(),
        "notify_send": shutil.which("notify-send"),
        "models_dir": str(models_dir),
        "models": models.check_models(models_dir),
    }


def render(info: dict) -> str:
    lines = [f"python        {info['python']}", f"platform      {info['platform']}"]
    for mod in info["modules"]:
        status = mod.version if mod.ok else f"FAILED ({mod.error})"
        lines.append(f"{mod.name:<13} {status}")
    cameras = ", ".join(info["cameras"]) or "none found"
    lines.append(f"cameras       {cameras}")
    session = info["session"]
    lines.append(f"session       {session['session_type']} / {session['desktop']}")
    lines.append(f"notify-send   {info['notify_send'] or 'not found'}")
    if "models_dir" in info:
        lines.append(f"models dir    {info['models_dir']}")
        for status in info.get("models", []):
            label = f"{status.spec.key} model"
            state = "ok" if status.ok else status.state.upper()
            lines.append(f"{label:<13} {state}")
    return "\n".join(lines)


def is_healthy(info: dict) -> bool:
    """The Python side is healthy when every probed module imports."""
    return all(mod.ok for mod in info["modules"])


def main(models_dir: Path | None = None) -> int:
    info = collect(models_dir)
    print(render(info))
    return 0 if is_healthy(info) else 1


if __name__ == "__main__":
    sys.exit(main())
