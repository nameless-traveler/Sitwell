"""Where observations come from: a live camera or a recorded file. Both iterate the same way."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Protocol

from sitwell.keypoints import Observation
from sitwell.recording import read_recording
from sitwell.resources import StageTimer


class CameraError(RuntimeError):
    """The camera could not be opened or stopped delivering frames."""


class Detector(Protocol):
    def detect(self, frame_bgr: Any, timestamp_ms: int) -> Any: ...

    def close(self) -> None: ...


class ReplaySource:
    """Replays a recording instantly and identically every time."""

    def __init__(self, path: Path) -> None:
        self.recording = read_recording(Path(path))

    def __iter__(self) -> Iterator[Observation]:
        return iter(self.recording.observations)

    def close(self) -> None:
        pass

    def __enter__(self) -> ReplaySource:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def open_opencv_capture(device: str, size: tuple[int, int]) -> Any:
    import cv2  # imported here so replaying files stays light

    capture = cv2.VideoCapture(device, cv2.CAP_V4L2)
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # always read the newest frame, not a stale one
    return capture


class CameraSource:
    """Live camera at a capped frame rate. The camera is released on pause and on close."""

    def __init__(
        self,
        detector: Detector,
        device: str = "/dev/video0",
        fps: float = 4.0,
        size: tuple[int, int] = (640, 480),
        capture_factory: Callable[[str], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        max_read_failures: int = 5,
        timer: StageTimer | None = None,
        rate: Callable[[float], float] | None = None,
    ) -> None:
        if fps <= 0:
            raise ValueError("fps must be positive")
        self._detector = detector
        self._device = device
        self._fps = fps
        self._capture_factory = capture_factory or (lambda d: open_opencv_capture(d, size))
        self._clock = clock
        self._sleep = sleep
        self._max_read_failures = max_read_failures
        self.timer = timer
        self._rate = rate  # frames per second at time t, overriding fps
        self._cap: Any = None
        self._paused = False
        self._closed = False
        self._start: float | None = None
        self._last_ts_ms = -1

    def open(self) -> None:
        if self._cap is not None:
            return
        cap = self._capture_factory(self._device)
        if not cap.isOpened():
            cap.release()
            raise CameraError(
                f"Cannot open camera {self._device}. Is another program using it, "
                "or is your user missing permission (the 'video' group)?"
            )
        self._cap = cap

    def pause(self) -> None:
        """Release the camera so its light goes off. Frames stop until resume()."""
        self._paused = True
        self._release_capture()

    def resume(self) -> None:
        self._paused = False
        self.open()

    def close(self) -> None:
        self._closed = True
        self._release_capture()
        self._detector.close()

    def _release_capture(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def release(self) -> None:
        """Turn the camera off; the next open() or grab() turns it on again."""
        self._release_capture()

    def warm_up(self, frames: int) -> None:
        """Read and drop a few frames so a freshly opened camera can set its exposure."""
        self.open()
        for _ in range(frames):
            self._cap.read()

    def grab(self) -> Observation | None:
        """Read and analyze one frame now; None if the camera gave nothing."""
        self.open()
        if self._start is None:
            self._start = self._clock()
        capture_stage = self.timer.stage("capture") if self.timer else nullcontext()
        with capture_stage:
            ok, frame = self._cap.read()
        if not ok:
            return None
        now = self._clock()
        ts_ms = max(
            int((now - self._start) * 1000), self._last_ts_ms + 1
        )  # MediaPipe needs increasing
        self._last_ts_ms = ts_ms
        return Observation(now - self._start, self._detector.detect(frame, ts_ms))

    def __enter__(self) -> CameraSource:
        self.open()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __iter__(self) -> Iterator[Observation]:
        self.open()
        if self._start is None:
            self._start = self._clock()
        next_deadline = self._start
        failures = 0
        while not self._closed:
            fps = self._rate(self._clock() - self._start) if self._rate else self._fps
            interval = 1.0 / fps
            if self._paused:
                self._sleep(0.1)
                continue
            wait = next_deadline - self._clock()
            if wait > 0:
                self._sleep(wait)
            obs = self.grab()
            if obs is None:
                failures += 1
                if failures >= self._max_read_failures:
                    raise CameraError(f"Camera {self._device} stopped delivering frames.")
                self._sleep(interval)
                continue
            failures = 0
            yield obs
            # If processing ran long, carry on from now instead of bursting to catch up.
            next_deadline = max(next_deadline + interval, self._clock())
