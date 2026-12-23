# Sitwell

A local posture companion for Linux laptops. It watches through your webcam and tells you when you
have been slouching or sitting too close to the screen.

**Current state:** alerts are printed in the terminal. Desktop notifications, pause/snooze controls,
blink rate and 20-20-20 breaks are not built yet (see `docs/SPEC.md`).

## Privacy
Camera frames are processed in memory and never saved or sent anywhere. Sitwell stores only numbers:
your calibration, and landmark points if you choose to `record`.

## Setup
You need Linux, a webcam and [uv](https://docs.astral.sh/uv/).

```
uv sync --locked
curl -L --create-dirs -o ~/.local/share/sitwell/models/face_landmarker.task 'https://huggingface.co/litert-community/MediaPipe-FaceLandmarker/resolve/cfb66f449dc5cb9f8dada3d52174d4cdae1c9ef1/face_landmarker.task'
curl -L --create-dirs -o ~/.local/share/sitwell/models/pose_landmarker_lite.task 'https://huggingface.co/litert-community/MediaPipe-PoseLandmarker-Lite/resolve/105f65fd3484e46a25fe517a3722932d4392083c/pose_landmarker_lite.task'
uv run sitwell doctor
```
Sitwell never downloads anything itself. `doctor` should report both models as `ok`.

## Daily use
```
uv run sitwell calibrate    # sit the way you want to sit, hold still for 5 s
uv run sitwell posture      # watch; stop with Ctrl-C
```
Calibrate again whenever you move the camera, your chair or the screen. Calibration is refused if
your face was not visible enough or you moved too much. Your shoulders must be in view: if they are
not, slouch detection is switched off (tilt the screen or sit back, then calibrate again).

## How alerts work
| Alert | Raised when | Cleared when |
|---|---|---|
| `slouch` | the face-to-shoulder gap is **85%** of your baseline or less | it is back to **92%** or more |
| `too_close` | your face looks **1.20x** your baseline size or more | it is back to **1.10x** or less |

- **The 20 seconds is a confirmation delay, not a cooldown.** Posture has to stay bad for 20 s in a
  row, so reaching for your coffee or glancing down does not set it off. If the average returns
  inside the limit before then, the count restarts from zero.
- **Clearing takes 5 s** of good posture. While an alert is active it is not raised again.
- **There is no cooldown yet.** After an alert clears, another 20 s of bad posture raises a new one.
- **The number on a `RAISED` line is not the limit.** It is your reading when the 20 s ran out. You
  may be far past the limit by then.
- **`now` and `average`:** `neck now 48%, average 69%` means this frame read 48% while the smoothed
  value, which makes the decision, was 69%. Smoothing lags a sudden change by a second or two. The
  status line shows the same pair as `48% (avg 69%)`.
- **Leaving:** if tracking is lost for more than 3 s, an active alert is cleared ("tracking lost")
  and everything starts fresh.
- **Turning or tilting your head** does not count as leaning in.
- **Very close to the screen** (about 2x), your shoulders may be near the edge of the picture and the
  neck reading becomes rough.

## Settings
Put a `[posture]` section in `~/.config/sitwell/config.toml`. `uv run sitwell config` prints every
value with an explanation. For example, to be alerted after 10 s:
```toml
[posture]
bad_seconds = 10
```

| Setting | Default | Meaning |
|---|---|---|
| `bad_seconds` | 20 | how long bad posture must last before an alert |
| `recover_seconds` | 5 | how long good posture must last to clear it |
| `slouch_drop` | 0.15 | slouch limit: shrink of the gap (0.15 means 85%) |
| `slouch_recover` | 0.08 | slouch clears below this shrink (0.08 means 92%) |
| `close_ratio` | 1.20 | too-close limit |
| `close_recover` | 1.10 | too-close clears at this size or less |
| `smooth_seconds` | 1.5 | smoothing; larger ignores twitches more but reacts later |
| `gap_seconds` | 3 | lost tracking longer than this starts over |
| `calibration_seconds` | 5 | how long calibration takes |

## CPU and memory
The report printed on exit shows CPU for the Sitwell process only, two ways: as a share of **one
core** (what `top` shows) and of **all CPUs** (what a system-wide task manager shows). The budget is
15% of one core and 400 MB of RAM.

To trade accuracy for CPU: `--fps` (default 4), `--pose-every N` (the shoulder model runs on every
Nth frame, default 4), `--width` and `--height`. `--no-pose` is cheapest but turns slouch detection
off.

## Other commands
| Command | What it does |
|---|---|
| `run` | camera loop only, to check detection and measure CPU and RAM |
| `record FILE` | save landmark numbers (not images); `recordings/` is ignored by git |
| `replay FILE` | summarize a recording |
| `posture --replay FILE` | run the detectors on a recording instead of the camera |
| `synth KIND FILE` | make a synthetic recording for testing |

Run any command with `--help` for its options.

## Development
`./scripts/check.sh` runs lint, the format check and the tests. CI runs the same script.

MIT license.
