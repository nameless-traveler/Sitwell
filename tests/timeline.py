"""Build synthetic sequences out of segments, on a continuous clock (no real waiting)."""

from sitwell import synthetic
from sitwell.keypoints import KEYPOINTS, Observation


def turned_away(frames):
    out = []
    for frame in frames:
        points = frame.points.copy()
        points[KEYPOINTS.index("nose_tip"), 0] += 0.05  # nose towards one cheek
        out.append(Observation(frame.t, points))
    return out


def timeline(*segments, fps=4.0):
    """segments are (kind, seconds); kind may also be "turned"."""
    frames, start = [], 0.0
    for kind, seconds in segments:
        part = synthetic.generate("good" if kind == "turned" else kind, seconds, fps)
        if kind == "turned":
            part = turned_away(part)
        frames += [Observation(start + f.t, f.points) for f in part]
        start += seconds
    return frames
