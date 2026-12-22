# Working on hostd v2

Read `plan.md` first. Its principle decides every change: **hostd is
glue**. Before writing code, ask in order: does a standard tool do it (use it)?
can a file in a standard format say it (write the file)? Only then write code,
and keep it small. Every Rust module's first doc comment says what it
connects (`//! Connects: A → B`); a module that connects nothing is deleted.

## Checks

- `make check`: everything CI blocks on. Run it before saying a task is done.
  - `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings` (pedantic, no `unsafe`)
  - `cargo test` (unit tests, property tests, the API over a fake systemd)
  - the shell: `ruff check`, `pyright` (its logic), `python3 -m unittest discover -s shell/tests`
  - `scripts/budget.py`: at most 3000 code lines of Rust, 6000 of shell, 900 of the remote and 600 of the TV app, and the module rule
  - `scripts/check-apps.py`: Podman's Quadlet generator reads `apps/*`, every health check is valid sh
- `make fast`: the checks the Claude Code Stop hook runs (cargo and python3 only).
- `make live`: the daemon against your own user systemd (starts and stops a unit).
- `make session`: the TV's session in a container (sway headless, hostd, the
  shell, real Wayland and X11 windows): apps open on their own workspace in
  front, close within 1.5 s and are forgotten. Run it before anything reaches core.
- `make remote`: the remote's page (`apps/remote`) in a real browser against its
  real server. Never give a test `/dev/uinput`: it moves this machine's mouse.
- `make tv`: the TV app (`apps/tv`) itself, mpv and Chromium, on a headless sway with
  test pictures as channels; what it showed is in `target/tv`. `make channels`: which
  real channels answer now (not a gate: a station may be off the air).
- `make e2e`: the .deb on a Debian 13 container booted with systemd: install,
  apps, app folders, Caddy, update and rollback, reboot, removal (podman).

## Rules

- Every bug fix starts with a failing test that shows the bug.
- No new dependency without a reason in the commit message; `cargo deny check` must pass.
- No `unwrap()` outside tests; errors carry what failed and why.
- The shell has no logic: anything that decides goes in the daemon or in the
  shell's pure `core/` and `views.py`, with tests.
- A change that contradicts `plan.md` adds a record in `docs/decisions/` first.
- Keep docs in step: `README.md` for users, the module comments for code.
