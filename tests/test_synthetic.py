from pathlib import Path

import numpy as np
import pytest

from sitwell import recording, synthetic

FIXTURES = Path(__file__).parent / "fixtures"


def _eye_aspect_ratio(obs, side):
    p = [obs.point(f"eye_{side}_{i}")[:2] for i in range(1, 7)]
    vertical = np.linalg.norm(p[1] - p[5]) + np.linalg.norm(p[2] - p[4])
    return vertical / (2 * np.linalg.norm(p[0] - p[3]))


def test_frame_count_and_timing():
    frames = synthetic.generate("good", seconds=10, fps=4)
    assert len(frames) == 40
    assert frames[1].t == pytest.approx(0.25)


def test_good_and_slouch_are_present_and_absent_is_not():
    assert all(f.face_found and f.pose_found for f in synthetic.generate("good", 5))
    assert all(f.face_found and f.pose_found for f in synthetic.generate("slouch", 5))
    assert not any(f.present for f in synthetic.generate("absent", 5))


def test_slouch_differs_from_good_well_beyond_the_sway():
    good = synthetic.generate("good", 5)[0]
    slouch = synthetic.generate("slouch", 5)[0]

    def face_width(o):
        return o.point("cheek_left")[0] - o.point("cheek_right")[0]

    assert face_width(slouch) > 1.2 * face_width(good)
    assert slouch.point("nose_tip")[1] - good.point("nose_tip")[1] > 0.05
    assert good.point("shoulder_left")[1] - slouch.point("shoulder_left")[1] > 0.02


def test_open_eyes_have_a_realistic_aspect_ratio():
    frame = synthetic.generate("good", 5)[3]
    assert _eye_aspect_ratio(frame, "left") == pytest.approx(0.30, abs=0.01)
    assert _eye_aspect_ratio(frame, "right") == pytest.approx(0.30, abs=0.01)


def test_generation_is_deterministic():
    first = recording.observation_digest(synthetic.generate("good", 5))
    second = recording.observation_digest(synthetic.generate("good", 5))
    assert first == second


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        synthetic.generate("dancing")


@pytest.mark.parametrize("kind", synthetic.FIXTURE_KINDS)
def test_committed_fixtures_match_the_generator(kind):
    meta = {"source": "synthetic", "kind": kind, "fps": 4.0}
    expected = recording.dumps(synthetic.generate(kind), meta)
    assert (FIXTURES / f"{kind}.jsonl").read_text(encoding="utf-8") == expected
