import json

import numpy as np
import pytest

from sitwell import recording, synthetic
from sitwell.keypoints import KEYPOINTS


def test_round_trip_preserves_observations_and_nans(tmp_path):
    frames = synthetic.generate("good", seconds=3) + synthetic.generate("absent", seconds=1)
    path = tmp_path / "r.jsonl"
    assert recording.write_recording(path, frames, {"source": "test"}) == len(frames)
    loaded = recording.read_recording(path)
    assert loaded.meta["source"] == "test"
    assert len(loaded.observations) == len(frames)
    for original, back in zip(frames, loaded.observations, strict=True):
        assert back.t == pytest.approx(original.t, abs=1e-4)
        np.testing.assert_allclose(back.points, original.points, atol=1e-5, equal_nan=True)


def test_digest_survives_a_round_trip_and_tells_streams_apart(tmp_path):
    good = synthetic.generate("good", seconds=3)
    path = tmp_path / "r.jsonl"
    recording.write_recording(path, good)
    loaded = recording.read_recording(path).observations
    assert recording.observation_digest(loaded) == recording.observation_digest(good)
    assert recording.observation_digest(good) != recording.observation_digest(
        synthetic.generate("slouch", seconds=3)
    )


def test_dumps_is_deterministic():
    frames = synthetic.generate("slouch", seconds=2)
    assert recording.dumps(frames) == recording.dumps(frames)


def test_recording_stores_numbers_only():
    text = recording.dumps(synthetic.generate("good", seconds=1))
    header = json.loads(text.splitlines()[0])
    assert header["keypoints"] == list(KEYPOINTS)
    assert len(KEYPOINTS) < 30  # a few named points, not a face mesh


@pytest.mark.parametrize(
    "header",
    [
        {"format": "something-else", "version": 1},
        {"format": recording.FORMAT, "version": 99},
        {"format": recording.FORMAT, "version": recording.VERSION, "keypoints": ["nope"]},
    ],
)
def test_bad_headers_are_rejected(tmp_path, header):
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps(header) + "\n")
    with pytest.raises(ValueError):
        recording.read_recording(path)


def test_empty_file_is_rejected(tmp_path):
    path = tmp_path / "empty.jsonl"
    path.write_text("")
    with pytest.raises(ValueError):
        recording.read_recording(path)
