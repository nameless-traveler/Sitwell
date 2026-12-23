"""Settings: one TOML file with sane defaults. Every threshold lives here."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from sitwell import paths


class ConfigError(ValueError):
    """The settings file is missing, unreadable, or has an invalid value."""


@dataclass(frozen=True)
class PostureConfig:
    calibration_seconds: float = 5.0
    slouch_drop: float = 0.15
    slouch_recover: float = 0.08
    close_ratio: float = 1.20
    close_recover: float = 1.10
    bad_seconds: float = 20.0
    recover_seconds: float = 5.0
    smooth_seconds: float = 1.5
    gap_seconds: float = 3.0

    def __post_init__(self) -> None:
        for item in fields(self):
            value = getattr(self, item.name)
            if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
                raise ConfigError(f"posture.{item.name} must be a positive number, got {value!r}")
        if not 0 < self.slouch_recover < self.slouch_drop < 1:
            raise ConfigError("posture: need 0 < slouch_recover < slouch_drop < 1")
        if not 1 < self.close_recover < self.close_ratio:
            raise ConfigError("posture: need 1 < close_recover < close_ratio")


@dataclass(frozen=True)
class Config:
    posture: PostureConfig = field(default_factory=PostureConfig)


_DESCRIPTIONS = {
    "calibration_seconds": "how long to sit still while calibrating",
    "slouch_drop": "slouch when the head-to-shoulder gap shrinks by this fraction of your baseline",
    "slouch_recover": "slouch ends once the shrink is below this (smaller than slouch_drop)",
    "close_ratio": "too close when your face looks this many times bigger than at baseline",
    "close_recover": "too close ends once the face is below this many times baseline",
    "bad_seconds": "how long bad posture must last before an event is raised",
    "recover_seconds": "how long good posture must last before the event is cleared",
    "smooth_seconds": "smoothing time: larger values ignore brief twitches more",
    "gap_seconds": "if tracking is lost for longer than this, start fresh",
}


def default_config_path() -> Path:
    override = os.environ.get("SITWELL_CONFIG")
    if override:
        return Path(override).expanduser()
    return paths.config_dir() / "config.toml"


def load_config(path: Path | None = None) -> Config:
    """Load the settings: defaults if the default file is absent, an error if a named one is."""
    explicit = path is not None or bool(os.environ.get("SITWELL_CONFIG"))
    path = path or default_config_path()
    if not path.is_file():
        if explicit:
            raise ConfigError(f"settings file not found: {path}")
        return Config()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    unknown_sections = set(raw) - {"posture"}
    if unknown_sections:
        raise ConfigError(f"{path}: unknown section(s) {sorted(unknown_sections)}; use [posture]")
    table = raw.get("posture", {})
    known = {item.name for item in fields(PostureConfig)}
    if set(table) - known:
        unknown = sorted(set(table) - known)
        raise ConfigError(f"{path}: unknown posture setting(s) {unknown}; known: {sorted(known)}")
    values = {}
    for key, value in table.items():
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ConfigError(f"{path}: posture.{key} must be a number, got {value!r}")
        values[key] = float(value)
    try:
        return Config(PostureConfig(**values))
    except ConfigError as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def to_toml(config: Config) -> str:
    lines = ["[posture]"]
    for item in fields(PostureConfig):
        lines.append(f"# {_DESCRIPTIONS[item.name]}")
        lines.append(f"{item.name} = {getattr(config.posture, item.name)!r}")
    return "\n".join(lines) + "\n"
