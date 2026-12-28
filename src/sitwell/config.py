"""Settings: one TOML file with sane defaults. Every threshold lives here."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from sitwell import paths


class ConfigError(ValueError):
    """The settings file is missing, unreadable, or has an invalid value."""


def _require_positive(section: str, config: object) -> None:
    for item in fields(config):
        value = getattr(config, item.name)
        if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
            raise ConfigError(f"{section}.{item.name} must be a positive number, got {value!r}")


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
        _require_positive("posture", self)
        if not 0 < self.slouch_recover < self.slouch_drop < 1:
            raise ConfigError("posture: need 0 < slouch_recover < slouch_drop < 1")
        if not 1 < self.close_recover < self.close_ratio:
            raise ConfigError("posture: need 1 < close_recover < close_ratio")


@dataclass(frozen=True)
class BlinkConfig:
    blink_fps: float = 12.0
    sample_seconds: float = 10.0
    sample_every_seconds: float = 60.0
    closed_ratio: float = 0.75
    open_ratio: float = 0.85
    max_blink_seconds: float = 0.5
    blink_history_seconds: float = 300.0
    blink_min_seconds: float = 25.0
    low_blinks_per_minute: float = 8.0
    ok_blinks_per_minute: float = 11.0

    def __post_init__(self) -> None:
        _require_positive("blink", self)
        if not self.closed_ratio < self.open_ratio <= 1:
            raise ConfigError("blink: need closed_ratio < open_ratio <= 1")
        if not self.sample_seconds < self.sample_every_seconds:
            raise ConfigError("blink: sample_seconds must be shorter than sample_every_seconds")
        if not self.low_blinks_per_minute < self.ok_blinks_per_minute:
            raise ConfigError("blink: need low_blinks_per_minute < ok_blinks_per_minute")
        sampled = self.blink_history_seconds * self.sample_seconds / self.sample_every_seconds
        if self.blink_min_seconds > sampled:
            raise ConfigError("blink: blink_min_seconds is more than the history can ever hold")


@dataclass(frozen=True)
class BreakConfig:
    break_every_minutes: float = 20.0
    break_away_seconds: float = 20.0
    turned_away: float = 0.2

    def __post_init__(self) -> None:
        _require_positive("breaks", self)


@dataclass(frozen=True)
class WatchConfig:
    watch_fps: float = 2.0

    def __post_init__(self) -> None:
        _require_positive("watch", self)


@dataclass(frozen=True)
class NudgeConfig:
    cooldown_minutes: float = 10.0
    max_nudges_per_hour: float = 8.0
    snooze_minutes: float = 5.0
    away_after_seconds: float = 60.0
    away_check_seconds: float = 10.0

    def __post_init__(self) -> None:
        _require_positive("nudge", self)


@dataclass(frozen=True)
class Config:
    posture: PostureConfig = field(default_factory=PostureConfig)
    blink: BlinkConfig = field(default_factory=BlinkConfig)
    breaks: BreakConfig = field(default_factory=BreakConfig)
    watch: WatchConfig = field(default_factory=WatchConfig)
    nudge: NudgeConfig = field(default_factory=NudgeConfig)


SECTIONS = {
    "posture": PostureConfig,
    "blink": BlinkConfig,
    "breaks": BreakConfig,
    "watch": WatchConfig,
    "nudge": NudgeConfig,
}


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
    "blink_fps": "frame rate during a blink sample (blinks are too quick for the normal rate)",
    "sample_seconds": "length of each blink sample",
    "sample_every_seconds": "how often a blink sample is taken",
    "closed_ratio": "eyes count as closed below this fraction of their usual opening",
    "open_ratio": "eyes count as open again above this fraction",
    "max_blink_seconds": "a longer closure is looking down or resting, not a blink",
    "blink_history_seconds": "the blink rate is worked out over this much recent time",
    "blink_min_seconds": "sampled time needed before the blink rate is judged",
    "low_blinks_per_minute": "warn when the blink rate is below this",
    "ok_blinks_per_minute": "clear the warning when the rate is back to this",
    "break_every_minutes": "screen time before a break is due",
    "break_away_seconds": "how long you must look away or be gone for it to count",
    "turned_away": "head turn beyond this counts as looking away (0 is facing the camera)",
    "watch_fps": "normal frame rate of `watch` between blink samples",
    "cooldown_minutes": "the same kind of notification at most once in this time",
    "max_nudges_per_hour": "never more notifications than this in any hour",
    "snooze_minutes": "length of a snooze when none is given",
    "away_after_seconds": "nobody seen for this long: release the camera",
    "away_check_seconds": "while away, look again this often",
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
    unknown_sections = set(raw) - set(SECTIONS)
    if unknown_sections:
        raise ConfigError(
            f"{path}: unknown section(s) {sorted(unknown_sections)}; known: {list(SECTIONS)}"
        )
    built = {}
    for section, cls in SECTIONS.items():
        table = raw.get(section, {})
        known = {item.name for item in fields(cls)}
        if set(table) - known:
            unknown = sorted(set(table) - known)
            raise ConfigError(
                f"{path}: unknown {section} setting(s) {unknown}; known: {sorted(known)}"
            )
        values = {}
        for key, value in table.items():
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ConfigError(f"{path}: {section}.{key} must be a number, got {value!r}")
            values[key] = float(value)
        try:
            built[section] = cls(**values)
        except ConfigError as exc:
            raise ConfigError(f"{path}: {exc}") from exc
    return Config(**built)


def to_toml(config: Config) -> str:
    lines = []
    for section, cls in SECTIONS.items():
        lines.append(f"[{section}]")
        for item in fields(cls):
            lines.append(f"# {_DESCRIPTIONS[item.name]}")
            lines.append(f"{item.name} = {getattr(getattr(config, section), item.name)!r}")
        lines.append("")
    return "\n".join(lines)
