# STATUS
Current slice: S3 (committed on branch s3-eyes, waiting for CI) | Check command: ./scripts/check.sh | CI: S0, S1, S2 green; S3 pending (user reports)
Python / MediaPipe: 3.13.5 / 1.2.3 | Desktop (X11/Wayland): X11 (XFCE)

## Stages (definitions and DoD in SPEC.md)
- [x] S0 Bootstrap (merged, CI green)
- [x] S1 Capture and landmarks (merged, CI green)
- [x] S2 Calibration and posture detectors (merged, CI green)
- [ ] S3 Blink, presence, breaks (local check green, 192 tests; confirmed live by user; CI pending)
- [ ] S4 Nudges and control
- [ ] S5 Summary and packaging
- [ ] Final acceptance (user runs the live checks in SPEC)

## Measurements (latest per stage)
| date | stage | avg CPU | peak RAM | notes |
|------|-------|---------|----------|-------|
| 2026-12-19 | S0 | n/a | n/a | no live app yet |
| 2026-12-20 | S1 | 13.3% of one core (1.7% of all 8 CPUs) | 286 MB | 228.8 s, 4 fps, default settings (pose every 4th frame, 640x480); face found 69%, pose 94% |
| 2026-12-23 | S2 | 13.4% of one core | 287 MB | live `posture` run; alerts confirmed by user |
| 2026-12-24 | S3 | 12.6% of one core (1.6% of all 8 CPUs) | 284 MB | 300 s `watch`, 3.6 fps average, break every 1 min for testing; face 80%, pose 100% |

## Decisions (one line each)
- Env: uv with a committed lockfile, hatchling build, ruff + pytest. Python 3.13 pinned in `.python-version`.
- Dependencies stay at the versions already in the user's venv (mediapipe 1.2.3 pinned); no upgrades for now (user's choice).
- One check command, `./scripts/check.sh` (ruff check, ruff format --check, pytest). CI runs the same, with uv 0.11.32 installed via pipx and `actions/checkout` pinned by SHA (v7.0.1).
- `sitwell doctor` reports versions, cameras, session type and notify-send. This machine: Debian 13, X11/XFCE, cameras /dev/video0 and /dev/video1, notify-send present.
- Licenses (checked on PyPI): mediapipe, opencv-contrib-python, absl-py, flatbuffers, tzdata: Apache-2.0; numpy, sounddevice, pytest, ruff, matplotlib and the rest: permissive (BSD/MIT/PSF); certifi: MPL-2.0. No GPL/AGPL. Native libraries bundled inside wheels were not audited.
- Camera: /dev/video0 is the primary webcam (user confirmed).
- Models: MediaPipe 1.2.3 bundles none. The user downloads two pinned files (face_landmarker.task, pose_landmarker_lite.task) into ~/.local/share/sitwell/models; Sitwell verifies their SHA-256 and never downloads.
- Landmarks: 21 named keypoints per frame, numbers only, stored as JSON Lines. Real recordings stay in the gitignored `recordings/`; committed fixtures are synthetic (the repo is public).
- Pose model runs on every 4th frame by default (`--pose-every 4`, last result reused): about 14 ms per frame saved. Camera stays 640x480 (320x240 saved only ~0.4% CPU).
- CPU is measured for the Sitwell process only: 100% = one core, also shown as a share of all CPUs. Budget stays at 15% of one core.
- numpy's reversed-channel copy cost ~9 ms per frame on this laptop; OpenCV's cvtColor costs ~0.9 ms. The run report shows per-stage CPU (`cost/frame`, `typical`, `first call`).
- numpy and opencv-contrib-python are now declared directly (ranges in pyproject); the lockfile still pins the versions already installed.
- Posture: slouch = face-to-shoulder gap (in shoulder widths) at or below 85% of baseline; too close = face at or above 1.20x baseline (larger of width and height, so head turns and tilts do not count).
- Decisions use a smoothed value (1.5 s); bad must last 20 s, good 5 s, to change state; tracking lost over 3 s starts over. No cooldown until S4.
- Alerts and status lines show both this frame's reading and the average (user found the average alone misleading).
- Thresholds live in `config.toml`; baseline is local JSON. README documents the behaviour, and tests keep its defaults and model links matching the code.

- Blinks are sampled, not watched all the time: `watch` runs at 2 fps with 10 s at 12 fps in every minute. Rate covers 5 min; warn below 8/min, clear at 11; first figure after about 3 min.
- Break: due after 20 min facing the screen; looking away (head turned or gone) for 20 s restarts it. Closed eyes while facing the screen do not count (user agrees).
- Calibration now stores the usual eye opening; older baselines still load.
- Blink count: 10 of 10 on the synthetic fixture in tests; a real-eye count has not been reported yet.

## Open questions for the user (batched, with recommended default)
- Real-eye blink count: record 15 s with 10 deliberate blinks and compare with `replay` (pass: 9 to 11).

## Tools (skills and scripts created, one line each)
