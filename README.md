# Sitwell

A local posture and eye-strain companion for Linux laptops. It watches through your webcam and tells
you when you have been slouching, sitting too close, blinking too little or working too long without
looking away.

**Current state:** alerts are printed in the terminal. Desktop notifications and pause/snooze
controls are not built yet (see `docs/SPEC.md`).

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
uv run sitwell watch        # posture, blinks and breaks; stop with Ctrl-C
```
Calibrate again whenever you move the camera, your chair or the screen. Calibration is refused if
your face was not visible enough or you moved too much. Your shoulders must be in view: if they are
not, slouch detection is switched off (tilt the screen or sit back, then calibrate again).
`uv run sitwell posture` watches posture only.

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

## Blinks
A blink takes a fraction of a second, too quick for the normal 2 frames per second. So `watch` runs
at 12 frames per second for **10 s in every minute** and estimates your rate from those samples.

- The first figure appears after 25 s of sampling, about **3 minutes** after you start. Until then
  the status line says `blinks measuring`.
- The rate covers the last 5 minutes. You are warned below **8 blinks a minute** and the warning
  clears at **11**. It is an estimate from short samples, not a medical measurement.
- Frames with your head turned or your face out of view are skipped. Eyes closed for longer than
  half a second (looking down, resting) do not count as a blink.
- Calibrate with your eyes open normally: the baseline is what "open" means for you.

## 20-20-20 breaks
A break is `DUE` after **20 minutes at the screen**. To take it, look far away (about 6 m) for
**20 s**.

- Only time spent facing the screen counts. Turning your head or leaving pauses the timer.
- **Looking away or leaving for 20 s restarts it**, whether or not a break was due. A glance back
  shorter than 1.5 s does not spoil the break.
- Sitwell judges this by your head, not your eyes: turn your head (or leave) so it knows you looked
  away. **Closing your eyes while facing the screen does not count**, because the rule is about
  looking far away.
- A due break is announced once and stays `DUE` until you take it.

## Settings
Put settings in `~/.config/sitwell/config.toml`, under `[posture]`, `[blink]`, `[breaks]` or `[watch]`. `uv run sitwell config` prints every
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
| `blink_fps` | 12 | `[blink]` frame rate during a sample |
| `sample_seconds` | 10 | length of a sample |
| `sample_every_seconds` | 60 | how often a sample is taken |
| `closed_ratio` | 0.75 | eyes closed below this fraction of normal |
| `open_ratio` | 0.85 | eyes open again above this fraction |
| `max_blink_seconds` | 0.5 | longer closures are not blinks |
| `blink_history_seconds` | 300 | time the rate covers |
| `blink_min_seconds` | 25 | sampled time before the rate is judged |
| `low_blinks_per_minute` | 8 | warn below this |
| `ok_blinks_per_minute` | 11 | clear the warning at this |
| `break_every_minutes` | 20 | `[breaks]` screen time before a break is due |
| `break_away_seconds` | 20 | how long to look away |
| `turned_away` | 0.2 | head turn that counts as looking away |
| `watch_fps` | 2 | `[watch]` normal frame rate of `watch` |

## CPU and memory
The report printed on exit shows CPU for the Sitwell process only, two ways: as a share of **one
core** (what `top` shows) and of **all CPUs** (what a system-wide task manager shows). The budget is
15% of one core and 400 MB of RAM.

`watch` runs slower (2 fps) than `posture` (4 fps) to pay for the blink samples. To trade accuracy
for CPU: `--no-blink`, `--fps`, `--pose-every N` (the shoulder model runs on every
Nth frame, default 4), `--width` and `--height`. `--no-pose` is cheapest but turns slouch detection
off.

## Other commands
| Command | What it does |
|---|---|
| `posture` | posture alerts only |
| `run` | camera loop only, to check detection and measure CPU and RAM |
| `record FILE` | save landmark numbers (not images); `recordings/` is ignored by git |
| `replay FILE` | summarize a recording, including the blink count |
| `posture --replay FILE` | run the detectors on a recording instead of the camera |
| `synth KIND FILE` | make a synthetic recording for testing |

Run any command with `--help` for its options.

## Development
`./scripts/check.sh` runs lint, the format check and the tests. CI runs the same script.

MIT license.
