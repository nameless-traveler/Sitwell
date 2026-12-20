"""Landmark recordings: one JSON header line, then one JSON line per observation.

Only numbers are stored, never images. The text format keeps recordings small, diffable and
safe to read back exactly: replaying a file always yields the same observations.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from sitwell.keypoints import KEYPOINTS, N_KEYPOINTS, Observation

FORMAT = "sitwell-landmarks"
VERSION = 1


@dataclass(frozen=True)
class Recording:
    meta: dict
    observations: list[Observation]


def _encode(obs: Observation) -> str:
    points = [None if np.isnan(p[0]) else [round(float(v), 5) for v in p] for p in obs.points]
    return json.dumps({"t": round(obs.t, 4), "p": points}, separators=(",", ":"))


def _decode(line: str) -> Observation:
    raw = json.loads(line)
    points = np.full((N_KEYPOINTS, 3), np.nan, dtype=np.float32)
    for i, p in enumerate(raw["p"]):
        if p is not None:
            points[i] = p
    return Observation(float(raw["t"]), points)


def dumps(observations: Iterable[Observation], meta: dict | None = None) -> str:
    header = {"format": FORMAT, "version": VERSION, "keypoints": list(KEYPOINTS), **(meta or {})}
    lines = [json.dumps(header, separators=(",", ":"))]
    lines.extend(_encode(obs) for obs in observations)
    return "\n".join(lines) + "\n"


def write_recording(
    path: Path, observations: Iterable[Observation], meta: dict | None = None
) -> int:
    """Write a recording and return the number of frames written."""
    observations = list(observations)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(observations, meta), encoding="utf-8")
    return len(observations)


def read_recording(path: Path) -> Recording:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        raise ValueError(f"{path}: empty file")
    meta = json.loads(lines[0])
    if meta.get("format") != FORMAT:
        raise ValueError(f"{path}: not a Sitwell landmark recording")
    if meta.get("version") != VERSION:
        raise ValueError(f"{path}: unsupported recording version {meta.get('version')!r}")
    if meta.get("keypoints") != list(KEYPOINTS):
        raise ValueError(f"{path}: keypoint list does not match this version of Sitwell")
    return Recording(meta, [_decode(line) for line in lines[1:] if line.strip()])


def observation_digest(observations: Iterable[Observation]) -> str:
    """A fingerprint of an observation stream; equal streams give equal digests."""
    digest = hashlib.sha256()
    for obs in observations:
        digest.update(_encode(obs).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()
