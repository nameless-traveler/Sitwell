# SPEC — Sitwell

## Goal
Run quietly in the background, watch through the webcam, and gently nudge the user about: slouching or forward head, sitting too close to the screen, low blink rate, and missed 20-20-20 breaks (every 20 min, look 20 ft away for 20 s). Useful all day without being annoying.

## Hard rules (never violated)
- **Privacy.** Frames are processed in memory only: never written to disk, never sent over a network, no telemetry. Only numbers (scores, counts, timestamps) and landmark sequences are stored. Real recordings stay local (`recordings/` is gitignored); only synthetic fixtures are committed, because the repo is public.
- **Budget** (dev laptop, 5-minute active run, camera on, numbers reported by the user): average CPU ≤ 15% (100% = one core; the run report also shows the share of all CPUs), peak RSS ≤ 400 MB. Away or paused: ≤ 2% CPU and camera released. If a target proves infeasible, measure and propose a new one; don't quietly miss it.
- **No nagging.** Nudges are rate-limited with cooldowns (same kind at most once per 10 min by default, configurable). Posture is the exception: it is one notification that stays while the problem lasts and closes when fixed, after the usual 20 s confirmation.
- **One config file** with sane defaults; all thresholds live there.

## Required capabilities (outcomes, not design)
- Live camera and recorded landmark sequences are interchangeable inputs, so all logic is testable without a camera.
- Calibration: the user sits well for a few seconds and a personal baseline is stored locally.
- Pause, resume, snooze and quit work without a terminal window open.
- Works on a Debian 13 desktop (X11 or Wayland). Detect which one is in use and note it in STATUS.
- On quit, the app prints the run's average CPU and peak RAM (and idle CPU if it spent time away or paused), so the user can report them.

## Stages
A stage is done only when every DoD item is proven by a test or measurement and ticked in STATUS.

### S0 Bootstrap
Build: repo skeleton, pinned environment, a single command that runs lint and tests, MediaPipe working on this machine, and a GitHub Actions workflow that runs that same command on every push.
DoD: the check command is green from a clean checkout; the CI workflow exists and the user reports it green after pushing the branch; Python and MediaPipe versions are recorded in STATUS; at least one real test passes.

### S1 Capture and landmarks
Build: live camera loop with capped or adaptive fps producing face (and pose if useful) landmarks; a recorder that saves landmark sequences (not images); a replay source that reads them.
DoD:
- Replaying a fixture twice gives identical output.
- The user's 5-minute live run (average CPU, peak RAM) is checked against the budget and recorded in STATUS.
- The camera is released on exit and on pause.
- Fixtures exist for good posture, slouching and absent. Ask the user to record these in one batch, or generate synthetic ones where a real recording isn't needed.

### S2 Calibration and posture detectors
Build: baseline calibration; forward-head/slouch and too-close detectors with smoothing and hysteresis.
DoD, on fixtures:
- Sustained bad posture (≥ a configurable number of seconds) raises exactly one event.
- A brief glitch shorter than that raises none.
- Recovery clears the state.
- All good-posture fixtures raise zero events.
- Each detector has its own tests.

### S3 Blink, presence, breaks
Build: blink detection with a rolling blink rate; presence (away) detection; a 20-20-20 timer that counts only while the user is present.
DoD:
- Blink count is within ±1 (or 10%) of a fixture with a known number of deliberate blinks (ask the user to record one).
- Away pauses the timer.
- Looking away or leaving for ≥ 20 s resets it.
- Time-based tests use a fake clock, with no real waiting.

### S4 Nudges and control
Build: desktop notifications, cooldowns and rate limits, snooze/pause/resume/quit reachable without a terminal, camera idle while away.
DoD:
- With a fake notifier and fake clock, sustained bad posture never exceeds the configured nudges per hour.
- Pause stops all nudges and releases the camera.
- Snooze expires correctly.
- Away-idle CPU ≤ 2%, as reported from the user's run.
- A manual smoke test with the user on the real desktop shows a notification and the controls working.

### S5 Summary and packaging
Build: local daily stats (numbers only), a report command, install and launch docs, an optional autostart.
DoD:
- A report generated from stored stats matches expectations derived from fixtures.
- Fresh-clone install instructions verified by following them literally.
- README is short and accurate.

## Final acceptance (project done)
All stage DoDs met, STATUS shows budget-compliant measurements, check green, then the user runs these live (the agent lists them in STATUS):
1. Slouch for 30 s: exactly one nudge.
2. Sit upright for 10 min: no nudges.
3. Lean toward the screen: a distance nudge.
4. Leave the desk: camera goes idle; return: it resumes.
5. Pause from the controls: no nudges, camera light off.
6. Run for 1 hour: budget holds.

## Out of scope
Cloud features, mobile, multi-user, training custom models, any UI beyond notifications and simple controls.
