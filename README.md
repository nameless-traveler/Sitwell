# Sitwell

A local posture and eye-strain companion for Linux laptops. It watches through your webcam and tells
you when you have been slouching, sitting too close, blinking too little or working too long without
looking away.

**Current state:** runs in the background with desktop notifications and controls. Daily summaries
and autostart are not built yet (see `docs/SPEC.md`).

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

## Running it in the background
```
uv run sitwell install-launchers    # once; `--remove` takes them away
```
Then start **Sitwell: Start** from the applications menu. No terminal is needed. You need to have
run `calibrate` first.

| Control | What it does |
|---|---|
| Pause | stops watching and turns the camera off |
| Resume | starts watching again, and ends a snooze |
| Snooze | keeps watching, but no notifications for 5 minutes |
| Status | shows whether it is watching, away or paused, and its CPU and RAM |
| Quit | stops the app and shows its CPU and RAM by state (watching, away, paused) |

Each control is a menu entry and a command (`sitwell pause`, `sitwell snooze 10`, and so on). The
notifications also have **Snooze** and **Pause** buttons. For one-click access, add the menu entries
to an XFCE panel launcher, or give the commands keyboard shortcuts.

**What you will see**
- **Posture (slouch, too close):** one notification that **stays on screen while the problem
  lasts**. About 5 s after you fix it, it changes to "Posture looks good" and goes away. If it is
  still there, you are still in that posture. It is not limited by the cooldown or the hourly cap.
- If you click it away, it comes back after 10 minutes if nothing has changed. **Sitwell: Status**
  tells you your posture at any moment.
- **Blink and break reminders** disappear on their own. Each kind comes at most once every **10
  minutes**, and never more than **8 an hour** in total.
- Nothing is shown while you are away, paused or snoozed. A snooze ends with the posture
  notification coming straight back if you still need it.

**When you step away:** after **60 s** with nobody in view the camera is released. Sitwell then
looks again every **10 s**, so **the camera light blinks briefly** until you are back. "Nobody in
view" means neither your face nor your shoulders are seen, so turning your head does not count.
Until then it keeps its normal rate (2 frames per second, with the blink samples). Only the
background app does this; `watch` and `posture` keep the camera on.

**Video calls:** another app may not be able to use the camera while Sitwell has it. Pause Sitwell
first. If the camera is already taken, Sitwell says so once and tries again every 30 s.

Pausing forgets the current posture and blink history. A pause longer than 20 s also restarts the
break count. The log (events and mode changes, no images) is `~/.local/state/sitwell/sitwell.log`.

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
- **How the average works.** It is not an average over your whole session. It is a running value
  that leans on the last few seconds: a change shows about two thirds after 1.5 s
  (`smooth_seconds`) and almost fully after 5 s. It is compared with your baseline, which is the
  typical (median) reading from calibration.
- **Time out of view is not counted.** After 3 s without you the average is thrown away. When you
  return it starts again from your first new reading, however long you were gone.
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
Put settings in `~/.config/sitwell/config.toml`, under `[posture]`, `[blink]`, `[breaks]`, `[watch]` or `[nudge]`. `uv run sitwell config` prints every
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
| `cooldown_minutes` | 10 | `[nudge]` gap between blink or break reminders; reshows a dismissed posture one |
| `max_nudges_per_hour` | 8 | most blink and break reminders in an hour |
| `snooze_minutes` | 5 | length of a snooze |
| `away_after_seconds` | 60 | release the camera after this long with nobody there |
| `away_check_seconds` | 10 | how often to look again while away |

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
| `daemon` | the background app, in the foreground of your terminal |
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
