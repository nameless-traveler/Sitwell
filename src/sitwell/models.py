"""The MediaPipe model files Sitwell needs, where they live, and how to verify them.

Sitwell never downloads anything itself: you fetch the files once and it checks them.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path


class ModelError(RuntimeError):
    """A model file is missing or does not match its pinned checksum."""


@dataclass(frozen=True)
class ModelSpec:
    key: str
    filename: str
    url: str
    sha256: str


FACE_MODEL = ModelSpec(
    key="face",
    filename="face_landmarker.task",
    url=(
        "https://huggingface.co/litert-community/MediaPipe-FaceLandmarker/resolve/"
        "cfb66f449dc5cb9f8dada3d52174d4cdae1c9ef1/face_landmarker.task"
    ),
    sha256="64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
)

POSE_MODEL = ModelSpec(
    key="pose",
    filename="pose_landmarker_lite.task",
    url=(
        "https://huggingface.co/litert-community/MediaPipe-PoseLandmarker-Lite/resolve/"
        "105f65fd3484e46a25fe517a3722932d4392083c/pose_landmarker_lite.task"
    ),
    sha256="59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
)

ALL_MODELS = (FACE_MODEL, POSE_MODEL)

OK = "ok"
MISSING = "missing"
BAD_CHECKSUM = "checksum mismatch"


@dataclass(frozen=True)
class ModelStatus:
    spec: ModelSpec
    path: Path
    state: str
    actual_sha256: str | None = None

    @property
    def ok(self) -> bool:
        return self.state == OK


def default_models_dir() -> Path:
    override = os.environ.get("SITWELL_MODELS")
    if override:
        return Path(override).expanduser()
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data_home) / "sitwell" / "models"


def required_specs(use_pose: bool = True) -> tuple[ModelSpec, ...]:
    return ALL_MODELS if use_pose else (FACE_MODEL,)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_models(models_dir: Path, specs: tuple[ModelSpec, ...] = ALL_MODELS) -> list[ModelStatus]:
    statuses = []
    for spec in specs:
        path = models_dir / spec.filename
        if not path.is_file():
            statuses.append(ModelStatus(spec, path, MISSING))
            continue
        actual = file_sha256(path)
        state = OK if actual == spec.sha256 else BAD_CHECKSUM
        statuses.append(ModelStatus(spec, path, state, actual))
    return statuses


def problem_text(statuses: list[ModelStatus]) -> str:
    """Explain what is wrong with the model files and exactly how to fix it."""
    lines = []
    for status in statuses:
        if status.ok:
            continue
        spec = status.spec
        if status.state == MISSING:
            lines.append(f"Missing model: {status.path}")
        else:
            lines.append(
                f"Checksum mismatch: {status.path}\n"
                f"  expected {spec.sha256}\n  got      {status.actual_sha256}\n"
                "  Delete it and download again. If it still differs, the pinned checksum "
                "may be wrong: report it instead of working around it."
            )
        lines.append(f"  curl -L --create-dirs -o {status.path} '{spec.url}'")
    return "\n".join(lines)
