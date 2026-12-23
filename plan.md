# hostd v2 plan

hostd v2 is glue. Standard tools do the work; hostd connects them only where
nothing else can. This file is the reference for every v2 change; a change that
contradicts it updates this file first (as a decision record, below).

## Status (2026-12-19)

M0–M4 are built and their exit checks pass: `make check` (Rust and shell gates,
3k/6k budget, app folders), `make live` (the daemon on a real user systemd),
`make e2e` (the package on a clean Debian 13 booted with systemd: install, apps,
Quadlet services, Caddy, update and rollback, reboot, removal), `make screen`
(the shell's screens). The repository is v2 only: v1 (Go) is on the `v1` branch
and the tag `v1-final`. M5, the cutover on core, is `docs/cutover.md`. Where the
build refined this plan, `docs/decisions/` says how and why.

## 1. Principle

Before adding anything, ask in this order:

1. Does a standard tool already do it? Use the tool.
2. Can a file in a standard format express it? Write the file.
3. Only then write code, and keep it small.

Every own module states in its doc comment the two things it connects. A module
that connects nothing is deleted.

## 2. Decisions

| Topic | Decision |
| --- | --- |
| Base OS | Debian 13 (NixOS considered and dropped: the problem is hostd's code, not the OS) |
| Strategy | Clean rewrite; v1 stays on its own branch (`v1`) and core ran it until the cutover |
| Daemon | Rust: errors and states must be handled, no nil, no data races |
| TV shell | Python + QML, a view only, strict type checking; golden-image tests carry over |
| Users | Just me, home LAN only |
| Cut from v1 | Seats/user switching, deploy module, add-on system, podman-compose, hostd-setup/hostd-admin, own CA, scoped tokens, rule engine, demo module |
| GPU | Everything on the NVIDIA card; jobs win: a game is refused while a GPU job runs, and the menu says which job |
| Updates | GitHub releases (docs/decisions/0013); a health check after each update goes back on failure |

Who does what:

| Concern | Done by | Own code |
| --- | --- | --- |
| Window apps | Podman Quadlet `.container` files with `X-Hostd-Surface=window` (docs/decisions/0015); `.desktop` files until their apps have moved | none (a format) |
| Services, containers | Podman Quadlet `.container` / `.volume` files, plus `X-Hostd-*` keys in `[Unit]` | none (a format) |
| Steam games | The `.desktop` files Steam writes in its Flatpak sandbox; hostd launches them with `-gamepadui` and keeps Steam running | tiny |
| Running, restarting, logs, health, boot order | systemd and Podman (`HealthCmd`, `Notify=healthy`, network-online wait) | none |
| HTTPS and routes | Caddy imports `~/.config/hostd/apps/*/Caddyfile`; a systemd `.path` unit reloads Caddy when they change; `tls internal` (Caddy's CA) | none (2 unit files) |
| API from the phone | Caddy, with basic auth, in front of hostd's unix socket | none |
| CLI from the laptop | `ssh core hostctl ...`: a thin client over the unix socket, authenticated by SSH | small |
| Secrets | Podman secrets (`Secret=` in Quadlet); hostd creates a missing one named by `X-Hostd-Secret` and shows it in the menu | small |
| Controller in the menu | python3-evdev in the shell, never grabbing; pads become the keys the menu knows (see docs/decisions/0012) | small |
| Phone or computer as a remote | `apps/remote`, optional: a page whose browser becomes an input device through uinput (docs/decisions/0016) | small |
| Live channels | `apps/tv`, optional: mpv over its JSON IPC, and Chromium for a channel that is only a page (docs/decisions/0018) | small |
| Scenes | Executable scripts in `~/.config/hostd/scenes/` that call hostctl | none |
| Rules | systemd units triggered by udev, `.path` or `.timer` | none |
| Display, audio | `swaymsg`, `wpctl`, called directly; a workspace per app from sway's window events (docs/decisions/0014) | small |
| Connection | the kernel's route (`ip`, `/sys/class/net`) and Debian's connectivity page, the one NetworkManager asks; shown by the clock and in Status | small |
| GPU rule | NVML compute-process check before starting an `X-Hostd-Gpu=game` app | small |
| Root setup | One `hostd` .deb: packages, NVIDIA driver 580 + container toolkit, Caddy, sysctl, udev, linger | none (packaging) |
| Updates | a short script installs the newest GitHub release's .deb, health-checks, and goes back | short script |

## 3. What hostd owns

At most 3k lines of Rust, plus the shell (at most 6k).

| Module | Connects |
| --- | --- |
| `catalog` | `.desktop` + Quadlet files → one list of apps |
| `launch` | that list → systemd (transient units over D-Bus with zbus for window apps; `systemctl --user` for Quadlet units) |
| `state` | systemd unit signals → one event stream on the unix-socket API |
| `gpu` | NVML → refusing a game launch while a compute job runs |
| `net` | the kernel's route and a page that answers everyone → the menu's connection sign |
| `secrets` | `X-Hostd-Secret` → Podman secrets, and their values → the menu |
| `hostctl` | the terminal → the unix-socket API |

## 4. Architecture

```
laptop ── ssh ──> hostctl ─┐
phone ── HTTPS ──> Caddy ──┼──> hostd (unix socket) ──> systemd / Podman ──> apps
                     │     │        │  reads                    ▲
                     │     │        ▼                           │
                     │     │   ~/.config/hostd/apps/  ── Quadlet files ─┘
                     │     │   + .desktop files (incl. Steam's)
                     └─────┼── imports apps/*/Caddyfile ──> web apps
TV: sway ── shell (view) ──┘
```

Adding Jupyter: drop `apps/jupyter/` in place. `catalog` sees the Quadlet file;
`secrets` creates `jupyter-token` because the file names it; systemd starts the
container (Podman waits for the network and runs the health check); the `.path`
unit reloads Caddy, which serves `https://jupyter.core.lan`; `state` sends an
event and the menu shows "Jupyter · running" with its token.

Starting a game during a training run: `gpu` finds a compute process on the
NVIDIA card through NVML, refuses the launch, and the menu shows
"GPU busy: <job>".

## 5. App folders

```
~/.config/hostd/apps/jupyter/
├── jupyter.container   # Quadlet: Image=, PublishPort=, Secret=, HealthCmd=, Notify=healthy
│                       # [Unit] X-Hostd-Secret=jupyter-token  X-Hostd-Gpu=compute
├── Caddyfile           # jupyter.core.lan { tls internal; reverse_proxy 127.0.0.1:8888 }
└── jupyter.desktop     # optional: name and icon in the menu
```

Steam needs no folder: its games' `.desktop` files are found where Steam writes
them (v1 already reads them: `modules/apps/catalog/desktop.go`). Unknown
`X-Hostd-*` keys are an error with the file and line.

## 6. Guardrails (CI blocks merging if any fails)

- Rust: `cargo clippy -- -D warnings -W clippy::pedantic`, `#![forbid(unsafe_code)]`
  in every crate, `cargo-deny` (FOSS licences only, advisories, no duplicates),
  `cargo nextest`, coverage floor 80% (`cargo-llvm-cov`), `cargo-mutants --in-diff`
  on changed code, `proptest` and `cargo-fuzz` for the `.desktop`/Quadlet key parsing.
- Python shell: `pyright --strict`, `ruff`, golden-image tests.
- Size budget, measured with `tokei`: at most 3k lines of Rust and 6k of shell.
  Going over needs a decision record.
- Every own module's doc comment names what it connects (checked in CI).
- End to end: CI installs the .deb on a clean Debian 13 VM, reboots, and checks
  that hostd, Caddy, the shell and every bundled app come up healthy.
- `CLAUDE.md`: the check commands, "failing test first for every bug", this
  plan's principle. A Claude Code Stop hook runs the fast checks before a task
  can finish.
- `docs/decisions/`: one short record per decision that changes this plan.

## 7. Milestones

Each ends with its exit check passing in CI; nothing starts before the previous
one is green.

| # | Scope | Exit check |
| --- | --- | --- |
| M0 | Workspace, CI gates, size budget, CLAUDE.md + hook, .deb build, VM test harness | An empty hostd .deb installs, starts and is removed cleanly in the VM |
| M1 | `catalog`, `launch`, `state`, `hostctl`, shell on the event stream | Chromium starts from the menu and via `ssh core hostctl`; a new app file appears in the menu within a second (a test covers v1's lost-refresh bug, `deploy/files/shell/hostd_shell/ui/menu.py:396-401`) |
| M2 | Steam via its `.desktop` files, the shell's controller reader, `swaymsg`/`wpctl` | Steam opens in Big Picture; a game from the menu runs in Big Picture; a controller navigates the menu |
| M3 | Quadlet services, Caddy snippets, `secrets`, `gpu`; migrate Jupyter and Opportunities | Both over HTTPS with one trusted root; Jupyter's token shown in the menu; a game refused while a CUDA job runs; containers have network after a cold boot |
| M4 | The scenes and rules in use, as scripts and units; update from GitHub releases and rollback script | A bad release rolls back by itself in the VM |
| M5 | Cutover | core reinstalled from scratch with the .deb, rebooted 3 times, everything up with no manual step; v1 deleted |
| Later | Dolphin and other apps as app folders | — |

## 8. Machine constraints (core)

- GTX 1050 Ti, 4 GB, Pascal: driver 580 is the last line for it and CUDA 13 dropped
  it. Pin driver 580 and CUDA 12.x images; models must fit 4 GB.
- Ryzen 5 2400G, 11 GB RAM, one 238 GB NVMe, BIOS boot. A fresh install is fine.
- Debian 13: Podman 5.4 (hostd writes no Quadlet tooling; files are copied in),
  systemd 257. Caddy from the official static binary (Debian's 2.6 is old).

## 9. Risks

- **Rootless network at boot:** pasta copies the host's routes once, even under
  Quadlet. An `ExecStartPre` script checks that the rootless netns has a default
  route and restarts the containers if not (no hostd code). The cold-boot test
  covers it.
- **Caddy's root is not name-constrained:** a root trusted on the laptop could
  sign for any name. Accepted for a single-user LAN.
- **Controller handling:** Wiimote and per-player features are dropped.
  input-remapper was not good enough on the TV; the shell reads pads itself
  (docs/decisions/0012).
- **Steam's `.desktop` files:** confirm in M2 that Steam writes one for every
  installed game in the Flatpak sandbox.
- **Flatpak Steam quirks** under `-gamepadui` (power menu, fullscreen): power
  actions stay outside Steam; Steam stays running so game links reach a live
  Big Picture.
- **Pascal end of life:** a newer GPU later changes only the pinned driver and images.
- **Rust learning curve:** strict gates and a small codebase keep AI-written code
  reviewable.
- **Performance:** menu input to screen under 50 ms; hostd idle CPU near 0 and
  under 30 MB RSS; checked in the VM test.
