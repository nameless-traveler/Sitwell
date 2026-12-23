# AGENTS.md — Sitwell

A local webcam posture and eye-strain companion that runs all day on a weak laptop.
- What to build and when it is done: `docs/SPEC.md`
- Where we are now: `docs/STATUS.md`

Read both at the start of every session. Link to them; never copy their content into other files.

## Lifecycle of every slice
Work in small slices (one stage, or part of one). Follow these steps in order. Never skip ahead, and never start the next slice until the user says so.
1. **Build, uncommitted.** From an up-to-date `main`, create a branch (`git switch -c <short-name>`). Write code and tests as uncommitted changes. Run the check command, then tell the user what to try by hand.
2. **Review loop.** Wait. The user tries it and either asks for changes or approves. Apply changes, re-run the check, wait again. Still uncommitted.
3. **Numbers.** Once the user says it is as intended, they run it and report average CPU and peak RAM themselves. Check them against the budget in `docs/SPEC.md`. If within budget, record them in STATUS and continue to step 4. If over, say so, propose a fix, and return to step 2.
4. **Commit.** Commit on the branch (one commit, or a few logical ones), including the STATUS update. Message: what changed, check result, the reported numbers. Use the existing git config identity; never change it. Then stop and name the branch.
5. **User pushes and merges.** The user pushes the branch, checks CI, and merges into `main` themselves. If CI fails they will tell you: fix it on the same branch in a new commit, then stop again.
6. **Sync.** When the user says to synchronize: fetch, switch to `main`, `git pull --ff-only`, delete the merged local branch, and report the repo state.

Never push, merge, or commit on `main`. Never rewrite history after step 4.

## When blocked
If a step fails, or anything must be downloaded or installed locally (packages, models, system tools, drivers), stop. Say exactly what is needed (command or link) and why, ask the user to do it, and wait for their confirmation. Never download or install anything yourself.

## How to work
- **Outcomes are fixed, methods are yours.** Choose libraries, structure and algorithms freely. Log each non-obvious choice as one line under "Decisions" in STATUS.
- **Nothing is done without proof:** a passing test or a measured number. Run the project's check command (created in S0) before handing anything to the user.
- **Ask the user only** for (a) product decisions the spec leaves open, or (b) things that need their camera, body or desktop (recording fixtures, live acceptance checks). Batch questions in one message, each with your recommended default. Otherwise decide and log it.
- **Privacy and budget rules in the spec are hard.** Never weaken them to make something easier.
- **README:** update it in the same slice whenever behaviour a user sees changes.
- **License:** MIT (`LICENSE`). Keep dependencies MIT-compatible (no GPL/AGPL) and log each new dependency's license under Decisions.
- **Save tokens:** use targeted grep/tail instead of re-reading big files or logs. Keep this file under ~60 lines and STATUS under ~80 (compact old entries).
- **Rule of three:** when you run the same multi-step workflow a third time (e.g. record a fixture, replay it, run the tests), turn it into a reusable skill or script in whatever form your harness supports. Keep it short and single-purpose, and add one line under "Tools" in STATUS.

## Environment
Debian 13, 8 GB RAM, Intel i3-1125G4, no discrete GPU: CPU only. Debian 13's default Python is 3.13, so verify which Python version your MediaPipe build supports and pin a working one (for example with `uv`). Record it in STATUS.
