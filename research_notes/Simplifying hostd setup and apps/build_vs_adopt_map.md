# Build vs. adopt map for hostd (as of 2026-12-18)

Repo facts come from read-only inspection of /media/ed/D/Davit/projects/hostd at commit 0eea64e plus the uncommitted working tree. Line counts are `wc -l`, including comments and blank lines. Go "non-test" excludes `*_test.go`. Python "non-test" excludes `test_*.py`. Web facts carry inline links. Repo facts are cited as file paths.

## Q1. Inventory: what hostd is made of and how big each part is

### Takeaway
hostd has about 39,000 lines of non-test Go, 25,600 lines of Go tests, about 5,000 lines of non-test Python (mostly the shell), 4,500 lines of Python tests and 2,000 lines of QML. The largest hand-written areas are the apps module (6.2k Go), the core engine/API/store (4.5k), the deploy/installer package (3.75k Go), display/sway (3.5k), sdk (2.9k), hostctl (3k), evdev input (2.7k), the deploy module (2k) and the menu shell (4.4k Python + 2k QML). It already uses the obvious Go libraries (go-systemd, godbus, cobra, BurntSushi/toml, coder/websocket, modernc sqlite, fsnotify), so many "use a library" wins are already taken.

### Cited Findings (repo)
- Totals: Go non-test 39,001; Go test 25,642; Python non-test 4,983; Python test 4,481. The shell's QML is 2,002 (`deploy/files/shell/qml`).
- Dependencies already adopted: `github.com/coreos/go-systemd/v22`, `github.com/godbus/dbus/v5`, `github.com/spf13/cobra`, `github.com/BurntSushi/toml`, `github.com/coder/websocket`, `modernc.org/sqlite`, `github.com/fsnotify/fsnotify`, `santhosh-tekuri/jsonschema`, `oklog/ulid` (`go.mod`).
- Git history: 304 commits since 2026-10-06. The files changed most often are design/plan.md (55), Makefile (47), internal/daemon/daemon.go (44), modules/apps/instances.go (34), modules/display/module.go (33), modules/apps/module.go (26), deploy/install.sh (26), cmd/hostctl/commands.go (26) (`git log --name-only`).

Sizes by subsystem (Go non-test / Go test, unless marked):

| Subsystem | Paths | Non-test | Tests | What it does |
|---|---|---|---|---|
| Core engine, bus, locks, registry, reconcile | `core/*.go` | ~1,750 (engine.go 900, registry.go 428) | (in 4,164) | Routes actions to modules with priorities, locks and chain depth |
| HTTP API | `core/api` | 1,477 | 1,258 | `net/http` ServeMux, token auth, websocket events, TLS listener, webhooks, OpenAPI (`docs/openapi.json`, 6.9k lines) |
| Resource store and audit | `core/resources`, `core/store`, `core/audit` | 1,272 | 850 | TOML resource files that are locked, versioned and audited |
| SDK and protocol for external modules | `sdk`, `internal/extmod`, `contract` | 2,924 + 863 + 274 | 1,490 + 418 | Module manifest, actions, schemas, wire protocol |
| hostctl CLI | `cmd/hostctl` | 3,053 | 1,192 | CLI driven by the manifest (cobra) |
| Daemon wiring, config, self-updater | `internal/daemon` | 1,029 (updater.go 197, tls.go) | 716 | |
| Apps module: instances, lifecycle, health | `modules/apps/*.go` | ~2,500 (instances.go 364, module.go 360, lifecycle.go 259) | | App instance state machine |
| App runners: transient systemd units and handoff | `modules/apps/runner/units` | 891 | 581 | Transient user units over D-Bus (`internal/systemd`, 395 lines) |
| App runners: podman/docker/compose | `modules/apps/runner/podman` | 914 | 472 | Shells out to `podman`, `podman compose` (compose.go) |
| App catalog (.desktop, Flatpak) | `modules/apps/catalog` | 1,394 (desktop.go 632, catalog.go 540) | 761 | Parses desktop entries, expands Exec, scans Flatpak exports, assigns IDs |
| App spec | `modules/apps/spec` | 520 | 43 | |
| Display: windows, bindings, launches, devices | `modules/display` (minus sway) | ~2,950 (actions.go 677, module.go 500, bindings.go 369) | 2,868 | |
| Sway IPC client | `modules/display/sway` | 487 (ipc.go is a hand-rolled i3-ipc codec) | 315 | |
| evdev input, controllers, Wiimote | `internal/evdev` | 2,729 (wiihid.go 507, input.go 440, controllers.go 369) | 1,678 | Raw /dev/input via `x/sys/unix`, grabs, gamepad nav, Wiimote IR pointer |
| Audio | `modules/audio` | 1,653 | 1,245 | Parses `pw-dump`, shells out to `wpctl`, MPRIS |
| Automation (scenes, rules, scripts) | `modules/automation` | 1,181 | 1,100 | rules.toml event→scene/script with cooldowns |
| Deploy module (git push → blue/green) | `modules/deploy` | 2,055 (deploy.go 554, config.go 306) | 1,133 | Git receive, build, run release on internal port, reverse proxy with drain (proxy.go 147), signed webhooks (webhook.go 137), SSH authorized keys |
| TLS CA | `internal/tlsca` | 478 | 189 | Own name-constrained CA, clients pin its fingerprint |
| Secrets | `internal/secrets`, `modules/apps/secrets.go` | 78 + 99 | 108 | 0600 files, unencrypted by design (package doc) |
| Updater/rollback | `internal/update`, `deploy/update.go`, `deploy/release.go`, `deploy/files/rollback.sh` | 236 + 164 + 186 + 59 sh | | versions/current/previous symlinks, ed25519-signed SHA256SUMS, rollback unit |
| Installer, add-ons, admin, users, seats | `deploy/*.go`, `cmd/hostd-setup`, `cmd/hostd-admin` | 3,753 (install.go 1,324, addons.go 708, users.go 308) + 311 + 184 | 2,495 + 247 | apt-get, non-free, NVIDIA, screen user, greetd autologin, SSH keys, binaries, menu token |
| Add-on scripts | `deploy/addons/*` | ~1,500 sh/py (nvidia hook 205, wg tool 201, steam games 259 py, dolphin games 289 py, seat helper 126+157) | 404 py tests | |
| Menu shell (PySide6/QML) | `deploy/files/shell` | 4,412 Python (views.py 540, ui/menu.py 496, core/nav.py 426) + 2,002 QML | 1,727 + 2,548 (`test/shell`) | XMB-style menu, notices server, OSD, backdrop |
| Small internals | `internal/{proc,seat,system,dbusx,execx,clock,notify,sdnotify,gpu,presence,...}` | each <700 | | |
| Packaging | `packaging/nfpm.yaml`, `packaging/hostd.service` | | | nfpm config already in the repo |

### Inferences
- About 60% of non-test Go is the platform itself (core, sdk, api, resources, hostctl, extmod), about 13k lines, which no FOSS product replaces one-for-one. The pieces that can be swapped are the edges: input, the installer, deploy, the shell and the game scanners.
- The churn hotspots are plan/design docs, daemon wiring, apps instances and the display module. Those are hostd's own logic, not reinvented infrastructure.

### Gaps
- I did not measure coverage or cyclomatic size per package. Line counts are a proxy only.

## Q2. Credible replacements, subsystem by subsystem

### Takeaway
The best adoption candidates are: (1) the shell plus the Steam/Dolphin game scanners, which could be shrunk or replaced by ES-DE or Steam Big Picture in gamescope; (2) the deploy module, which could be replaced by Quadlet `.container`/`.build` units with `podman auto-update` behind a reverse proxy; (3) raw evdev parsing, which could move to holoplot/go-evdev; (4) the installer, which could become a .deb built with the nfpm config already in the repo; (5) an admin web UI from Cockpit + cockpit-podman instead of growing hostctl/API UI. Keep the TLS CA, the updater, the secrets store, the sway IPC client and the desktop-entry parser. Each is small, tested, and the alternatives are stale, system-only or outdated in Debian 13.

### Cited Findings

**Process supervision / app runners (units 891, podman 914, internal/systemd 395)**
- hostd already runs native and Flatpak apps as transient systemd user units over D-Bus through go-systemd (`modules/apps/runner/units/exec.go` package doc; `internal/systemd/systemd.go` StartTransient/Watch). This is already "adopt systemd". Keep.
- Quadlet generates systemd units from declarative `.container`, `.pod`, `.kube`, `.network`, `.volume`, `.build`, `.image` and `.artifact` files. Rootless files go in `~/.config/containers/systemd/`, and `AutoUpdate=registry|local` restarts units when the image changes — [podman-systemd.unit(5)](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
- Debian trixie ships podman 5.4.2 — [packages.debian.org](https://packages.debian.org/trixie/podman)
- The compose runner shells out to `podman compose` and the compose add-on installs `podman-compose` (`modules/apps/runner/podman/compose.go`, `deploy/addons/compose/addon.toml`).

**Deploy module (2,055 Go): git push → build → blue/green proxy → webhooks**
- hostd builds each release in `~/hostd/releases/<app>/<rev>-<time>`, runs it on an internal PORT, and lets its own proxy hold the public port and drain the old upstream (`modules/deploy/deploy.go` doc, `proxy.go`).
- Replacement: Quadlet `.build` + `.container` with `AutoUpdate=local` gives build-and-restart under systemd ([podman-systemd.unit(5)](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)). Caddy can front it as the reverse proxy. Caddy is in trixie as 2.6.2 — [packages.debian.org](https://packages.debian.org/search?keywords=caddy&searchon=names&suite=trixie&section=all).

**TLS/API (tlsca 478, core/api 1,477)**
- Caddy creates its own local CA (root + intermediate, built on Smallstep libraries) for IPs and internal names and tries to install the root into the system trust store. It is "trusted only where the CA's root certificate is installed" — [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)
- hostd's CA is name-constrained to the machine's names and private ranges, including Tailscale's, and clients pin it by fingerprint (`internal/tlsca/tlsca.go` header). The API is plain stdlib `net/http.ServeMux` (`core/api/api.go:89`), with no framework to drop.

**Updater/rollback (~650 lines incl. release verify and rollback.sh)**
- systemd-sysupdate does atomic A/B updates of files, directories or partitions, verified with SHA256SUMS. Its bundled services are system-level units, and the man page does not say it supports per-user use — [systemd-sysupdate(8)](https://www.freedesktop.org/software/systemd/man/latest/systemd-sysupdate.html)
- minio/selfupdate (Apache-2.0) offers checksum and code-signing checks (minisign files in the repo) for replacing a binary. It publishes no releases, and the README does not mention rollback — [GitHub](https://github.com/minio/selfupdate)
- hostd's updater runs without root in `~/.local/lib/hostd/versions/<v>` and checks ed25519-signed SHA256SUMS (`internal/update/update.go`, `deploy/release.go:111-127`). plan.md says "hostd never runs as root".

**Input / evdev (2,729 Go)**
- holoplot/go-evdev: MIT, pure Go with no cgo. Supports grab/ungrab/revoke, device info, abs axes and event codes generated from kernel headers, and ships list.go and uinput.go. It has only 33 commits and no tagged releases — [GitHub](https://github.com/holoplot/go-evdev)
- plan.md already lists "an `input` module out of display (and holoplot/go-evdev)" as next work (`plan.md`, Decoupling).
- `internal/evdev/input.go` reads /dev/input with `x/sys/unix` and `unsafe`. Over half of the package is controller profiles, players, gamepad nav and the Wiimote HID/IR pointer (wiihid.go 507, wiimote.go 267), which no library provides.

**Sway IPC (487 Go)**
- joshuarubin/go-sway: MIT, 14 commits, 44 stars, no releases — [GitHub](https://github.com/joshuarubin/go-sway)
- hostd's `modules/display/sway/ipc.go` is a small i3-ipc codec (magic, length and type header, JSON).

**Desktop-entry catalog (desktop.go 632 of catalog 1,394)**
- rkoesters/xdg/desktop (BSD-3) parses desktop files with localization. Its last pkg.go.dev publish looks about 5.5 years old. go-freedesktop/desktopentry wraps it and adds ShouldShowIn, Scan and Autostart — [search summary of pkg.go.dev/GitHub](https://pkg.go.dev/github.com/go-freedesktop/desktopentry); [rkoesters/xdg](https://github.com/rkoesters/xdg)
- In hostd's desktop.go, only `ParseDesktopEntry`, `unescapeValue`, `splitList` and `ExecArgs`/`stripFieldCodes` (about 230 lines) are generic parsing. The rest is hostd policy: Flatpak sandbox scanning, IDs, aliases and icons (function list in `modules/apps/catalog/desktop.go`).

**Admin UI**
- cockpit-podman 108-1 is in Debian trixie — [packages.debian.org](https://packages.debian.org/search?keywords=cockpit-podman&searchon=names&suite=trixie&section=all)

**TV launcher / menu shell (4.4k Python + 2k QML + 1.7k/2.5k tests) and game scanners (steam 259, dolphin 289 py)**
- ES-DE 3.5.0 was released 2026-09-30, with Linux x64/aarch64 AppImages. It is fully open source on Linux (the Android build is paid), adds many emulators, and can be built for KMS/direct framebuffer — [ES-DE](https://es-de.org/); [changelog](https://docs.es-de.org/changelog/); [PlayingTux](https://playingtux.com/en/articles/2026/09/es-de-v350-released/)
- Steam Big Picture in gamescope on Debian trixie is a known pattern. GamebianOS autologins into gamescope running Steam `-gamepadui` on trixie, building gamescope from source. Gamescope 3.16.22 is in Debian backports according to one project's issue. `gamescope-session-steam` is packaged in AUR/ALT/AerynOS, not visibly in Debian — [GamebianOS](https://github.com/GamebianOS/GamebianOS); [ace-os #25](https://github.com/AceMedia/ace-os/issues/25); [Repology](https://repology.org/project/gamescope-session-steam/packages)
- hostd's shell is also the session notification server (`org.freedesktop.Notifications`), the OSD and the backdrop, and it shows hostd-specific pages: services, users and seat switching, status (`docs/design.md`).

**WireGuard / Tailscale add-ons**
- `deploy/addons/wireguard/hostd-wg` (201 sh) + hook (91). `deploy/addons/tailscale/hook.sh` (96) installs and configures the upstream client.

### Inferences
Build-vs-adopt table. Deletion estimates are rough non-test and test lines.

| Subsystem | Recommendation | Replacement (license, local?) | Code that could go | What would be lost | Risk/effort |
|---|---|---|---|---|---|
| Transient-unit runner | **Keep**, already on systemd + go-systemd | — | 0 | — | — |
| Compose/podman runner | **Adopt Quadlet** for container apps: hostd writes `.container`/`.kube` files and starts the generated unit through the existing systemd runner | Podman Quadlet (Apache-2.0, local) | Most of runner/podman (~900 + ~470 tests). Removes the podman-compose dependency | Raw compose.yaml support (needs `.kube` or a conversion step); the docker runner | Medium: adopt/watch logic moves to unit names |
| Deploy module | **Strongest simplification target.** Replace git-push build, proxy and drain with Quadlet `.build` + `.container` + `AutoUpdate=local`, Caddy as proxy, and a git post-receive hook that only builds | Quadlet, Caddy (Apache-2.0), local | ~1,500 of 2,055 + ~800 tests (keep authkeys/webhook verify if wanted) | True zero-downtime cutover: a Quadlet restart is stop-then-start unless you run two units and switch Caddy upstreams; per-release dirs; hostd events | Medium-high. Debian's Caddy 2.6.2 is old; the upstream Caddy apt repo would be needed for current features |
| TLS CA | **Keep** | Caddy's local CA does not name-constrain and wants trust-store install | 0 (478 lines, tested) | Name constraints and fingerprint pinning if replaced | — |
| HTTP API/auth | **Keep**, stdlib only. Optionally generate clients from openapi.json (oapi-codegen, already planned) | — | Could drop hand-written `internal/client` (550) and clients/python (555) in favor of generated ones | — | Low |
| Secrets | **Keep** (177 lines). systemd-creds or podman secrets only if encryption at rest is wanted | — | ~0 | — | — |
| Updater/rollback | **Keep**. sysupdate is system-scope and hostd is deliberately root-free; selfupdate does not cover rollback | — | 0 | — | — |
| evdev | **Adopt go-evdev** for the raw layer (device open, ioctls, grab, event decode, enumeration). Keep profiles, players, nav and Wiimote | holoplot/go-evdev (MIT, pure Go) | Perhaps 400–700 lines of ioctl/decoding plus their fixtures | Control over ioctls. The library is young (no releases), so pin a commit | Low-medium, already planned |
| Sway IPC | **Keep** (487 lines). go-sway is small and inactive, so swapping just moves code you don't own | — | 0 | — | — |
| Desktop parser | **Keep**. The generic part is ~230 lines and the candidate libraries are stale | (rkoesters/xdg BSD-3 if wanted) | ≤230 | Exact Exec field-code handling | Low, low value |
| Audio | **Keep**: thin layer over pw-dump/wpctl, which already "adopts" PipeWire/WirePlumber | — | 0 | — | — |
| Automation | **Keep small** (1.2k). It is wired into hostd's priority, lock and chain-depth engine. Home Assistant or Node-RED would add a large stack for a rules.toml engine | (Home Assistant / Node-RED, unverified here) | 1.2k + 1.1k tests if dropped | Event-native rules on hostd actions | High effort, low payoff |
| Installer (install.go 1,324, users, seats) | **Shrink**: ship hostd as a .deb built from the existing `packaging/nfpm.yaml`, with Depends on sway/pipewire/podman/greetd and maintainer scripts for the screen user and greetd config. Keep `hostd-setup` for the per-user, root-free part | nfpm (MIT) / debhelper, apt | Perhaps half of install.go (package checks, apt-get, untar, binary download) and update.go download code if the update channel becomes an apt repo | The root-free "install in home folder" model and per-user update channel, which conflict with apt's system scope | Medium; a design choice, not just code |
| Add-on system (addons.go 708 + hooks) | **Shrink**: most add-ons are "install packages and a few files". Package-only add-ons (flatpak, compose, controllers) could be Debian packages or meta-packages. Keep the add-on manifest for user-facing toggles | apt meta-packages | A few hundred lines | One CLI for toggling | Low-medium |
| Admin UI | **Adopt Cockpit + cockpit-podman** for logs, services, containers and updates instead of building admin screens | Cockpit (LGPL), local web UI on port 9090 | Prevents future code more than it deletes current code | Not in hostd's design system | Low |
| Menu shell + game scanners | **Biggest decision.** For gaming, launch ES-DE (emulators, ROM scraping, Steam entries) or Steam Big Picture in gamescope as hostd apps, and drop `hostd-steam-games`/`hostd-dolphin-games` (548 py + 321 tests). Keep a much smaller shell for what only hostd does: notices, OSD, seat switch, services/status | ES-DE (MIT per its "fully open source" claim; license not verified here), Steam (proprietary client, not FOSS), gamescope (BSD-2, unverified) | Game list code (~550 py) and maybe the Games tab. A full replacement removes ~4.4k py + 2k QML + ~4k tests | One unified design across apps, services and users; the controller grab and Back handling contract; notices drawn in-design | High. Steam is not FOSS; ES-DE covers games, not services or users |
| WireGuard add-on | **Shrink**: use `wg-quick@.service` / systemd-networkd configs and keep only key and peer generation | wireguard-tools (GPL-2), systemd | ~150 of 201 sh | Custom UX | Low |
| Tailscale add-on | **Keep** (96-line hook around the upstream client). Headscale is an option for fully local control | — | 0 | — | — |

- Overall: realistic adoption deletes about 3–5k lines of non-test code plus a similar amount of tests: deploy (~1.5k), podman runner (~0.9k), game scanners (~0.55k), part of evdev (~0.5k), part of the installer (~0.6k) and the WireGuard tool (~0.15k). The core platform (~13k) remains. Replacing the shell outright would add about 6.4k more but loses hostd's main UX.

### Gaps
- I did not fetch current license and maintenance data for Home Assistant, Node-RED, Kodi, Pegasus, gamescope, Cockpit core, nfpm, Headscale or oapi-codegen. License notes for those are from memory and should be verified.
- I could not confirm whether Debian trixie or trixie-backports packages ES-DE, gamescope or gamescope-session.
- I did not verify that Quadlet `.build` with `AutoUpdate=local` gives an end-to-end git-push redeploy flow without extra glue. The docs page I read did not give the version that introduced it or mention compose.
- I did not find commit dates for go-sway or go-evdev; the pages showed only commit counts.

## Q3. Simplification targets vs. keep-as-is

### Takeaway
Code that is large for what it does: the deploy module (2k lines of reimplemented PaaS), the installer (1.3k-line install.go reimplementing package-manager work), the game list scanners, and the shell's size (4.4k Python + 2k QML + ~4k tests for a menu). Code that is small, well-tested and should stay: tlsca, secrets, update/release verify, sway IPC, systemd wrapper, audio, sdnotify/clock/proc helpers.

### Cited Findings
- Test-to-code ratios: display 2,868/3,535, automation 1,100/1,181, evdev 1,678/2,729, systemd 396/395, sway 315/487 (repo wc).
- plan.md itself calls out `modules/apps/instances.go` and display's large `Module` for splitting, a "gateway module for deploy's proxy and webhooks", and Steam's game list as a Python script that "should be an external module" (`plan.md`).
- The shell is tested in several layers: golden images, contrast checks and a live Wayland check (`plan.md`, shell section; `test/shell` 2,548 lines).

### Inferences
- When plan.md proposes a "gateway module" for the proxy and webhooks, that is the point to choose Caddy rather than grow hostd's own proxy.
- The shell's test volume shows heavy investment. If ES-DE or Big Picture take over gaming, the shell can lose the Games tab and its tests rather than be rewritten.
- The installer's complexity mostly comes from the choice to stay root-free with per-user installs. A .deb simplifies only if that choice is relaxed for the base system, with hostd-setup kept per-user.

### Gaps
- No runtime or ops data on which parts break most in the field. Git churn is only a proxy.

## Q4. Licensing and local-only operation

### Takeaway
Every recommended replacement is FOSS and runs locally: podman/Quadlet, Caddy, go-evdev (MIT), cockpit-podman, ES-DE (open source on Linux), wireguard-tools, nfpm. The exception is Steam: the Steam client is proprietary and needs Valve's online service, so a "Steam Big Picture as launcher" option breaks the FOSS rule. Present it only as an app hostd launches, never as the replacement shell.

### Cited Findings
- go-evdev MIT — [GitHub](https://github.com/holoplot/go-evdev); go-sway MIT — [GitHub](https://github.com/joshuarubin/go-sway); minio/selfupdate Apache-2.0 — [GitHub](https://github.com/minio/selfupdate); rkoesters/xdg BSD-3 — [search summary](https://github.com/rkoesters/xdg)
- ES-DE Linux releases are "fully open source and free"; the Android build is paid — [ES-DE](https://es-de.org/)
- Caddy's local CA runs entirely on the machine, with no ACME — [Caddy docs](https://caddyserver.com/docs/automatic-https)
- Debian trixie packages: podman 5.4.2, caddy 2.6.2, cockpit-podman 108 — [podman](https://packages.debian.org/trixie/podman), [caddy](https://packages.debian.org/search?keywords=caddy&searchon=names&suite=trixie&section=all), [cockpit-podman](https://packages.debian.org/search?keywords=cockpit-podman&searchon=names&suite=trixie&section=all)

### Inferences
- Tailscale's client is open source but uses a cloud coordination server by default. A fully local setup needs Headscale or plain WireGuard (not verified in this session).

### Gaps
- The exact licenses of podman, Caddy, Cockpit, ES-DE and gamescope were not read from their LICENSE files in this session.
