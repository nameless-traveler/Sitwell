# STATUS
Current slice: S0 (committed on branch s0-bootstrap, waiting for CI) | Check command: ./scripts/check.sh | CI: pending (user reports)
Python / MediaPipe: 3.13.5 / 1.2.3 | Desktop (X11/Wayland): X11 (XFCE)

## Stages (definitions and DoD in SPEC.md)
- [ ] S0 Bootstrap (local check green, 9 tests; CI result pending)
- [ ] S1 Capture and landmarks
- [ ] S2 Calibration and posture detectors
- [ ] S3 Blink, presence, breaks
- [ ] S4 Nudges and control
- [ ] S5 Summary and packaging
- [ ] Final acceptance (user runs the live checks in SPEC)

## Measurements (latest per stage)
| date | stage | avg CPU | peak RAM | notes |
|------|-------|---------|----------|-------|
| 2026-12-19 | S0 | n/a | n/a | no live app yet |

## Decisions (one line each)
- Env: uv with a committed lockfile, hatchling build, ruff + pytest. Python 3.13 pinned in `.python-version`.
- Dependencies stay at the versions already in the user's venv (mediapipe 1.2.3 pinned); no upgrades for now (user's choice).
- One check command, `./scripts/check.sh` (ruff check, ruff format --check, pytest). CI runs the same, with uv 0.11.32 installed via pipx and `actions/checkout` pinned by SHA (v7.0.1).
- `sitwell doctor` reports versions, cameras, session type and notify-send. This machine: Debian 13, X11/XFCE, cameras /dev/video0 and /dev/video1, notify-send present.
- Licenses (checked on PyPI): mediapipe, opencv-contrib-python, absl-py, flatbuffers, tzdata: Apache-2.0; numpy, sounddevice, pytest, ruff, matplotlib and the rest: permissive (BSD/MIT/PSF); certifi: MPL-2.0. No GPL/AGPL. Native libraries bundled inside wheels were not audited.

## Open questions for the user (batched, with recommended default)
- Which of /dev/video0 and /dev/video1 is the real webcam? Default: /dev/video0 (the second is often a metadata node).

## Tools (skills and scripts created, one line each)
