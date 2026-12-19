# hostd internal audit: what makes it hard to install, run and extend

All paths are relative to the repo root `/media/ed/D/Davit/projects/hostd` and were read at the working-tree state of 2026-12-18 (branch `main`, with uncommitted changes: the jupyter add-on is untracked, plus Steam `-gamepadui`, the sleep timer and shell edits). Line numbers are from that state. The "observed on core" facts come from the assignment, not from this repo.

## 1. What a fresh install requires (steps, privilege boundaries, concepts)

### Takeaway
A screen machine takes two documented steps on two privilege levels: an admin runs `sudo install.sh admin prepare --user screen` and reboots, then the `screen` user runs `install.sh`/`hostd-setup`. Each add-on then goes through `hostd-setup add` (user) or `sudo hostd-admin add` (root), and a remote device needs a token plus a CA-fingerprint login. The core install is short. What adds up is the number of concepts and commands: 3 binaries plus a shell script, and 2 users (admin and screen).

### Cited Findings
- The prerequisite is a fresh minimal Debian 13 with an admin sudo user. Step 1: `wget ... | tar xz; sudo ./hostd-main/deploy/install.sh admin prepare --user screen`, then reboot. Step 2: as the screen user, `./hostd-main/deploy/install.sh` (or `hostd-setup`) — [docs/install.md:5-20](docs/install.md)
- `hostd-admin prepare` installs packages (and the NVIDIA driver when it finds an NVIDIA GPU), creates the user, adds the video/render/input groups, subuids for Podman and lingering, turns off SSH password login and sets up Sway autologin. It installs no hostd — [docs/install.md:14](docs/install.md)
- The subuid range is hard-coded (`usermod --add-subuids 200000-265535`) and lingering is turned on in [deploy/install.go:408-417](deploy/install.go). The rootless Podman socket is enabled by symlinking `podman.socket` into the user's wants directory — [deploy/install.go:485-503](deploy/install.go)
- There are 3 separate privilege-split programs: `hostd-admin` (root: prepare, root add-ons, users, seats), `hostd-setup` (user: install/update/add/remove) and `hostctl` (API client) — [docs/security.md "Root: what uses it"](docs/security.md); [cmd/hostd-admin/main.go:79](cmd/hostd-admin/main.go) (`prepare, addons, add, remove, user, seats, uninstall`); [cmd/hostd-setup/main.go:87](cmd/hostd-setup/main.go) (`install, update, auto-update, uninstall, addons, add, remove, user`)
- The admin/user split is a deliberate design principle: "hostd never runs as root ... Root is only for hostd-admin ... kept separate on purpose" — [plan.md:8](plan.md)
- Add-ons split by privilege: user add-ons go through `hostd-setup add NAME`, root add-ons (marked `[root]`) through `sudo hostd-admin add NAME`. `hostd-setup` refuses a root add-on and names the admin command — [docs/install.md:30](docs/install.md); [docs/security.md](docs/security.md)
- The docs are inconsistent about who runs add-ons. deploy/addons/README.md says "runs them on `sudo hostd-setup add NAME`" — [deploy/addons/README.md:3](deploy/addons/README.md), while install.md says root add-ons go through `hostd-admin`. install.md's WireGuard and Tailscale examples also use `sudo ... hostd-setup add wireguard/tailscale` — [docs/install.md:123,137](docs/install.md), next to `sudo hostd-admin add tailscale` — [docs/install.md:136](docs/install.md)
- There are three install paths that the docs describe as "different layers": the full screen setup, a rootless "user's own hostd", and a headless `.deb` that needs manual `systemctl --user enable`, `loginctl enable-linger` and a hand-edited `modules = [...]` in hostd.toml — [docs/install.md:40-62](docs/install.md)
- Remote access needs, per device: `hostctl token create NAME --scopes ...` on the machine, `hostctl tls` to read the CA fingerprint, and `hostctl login <machine>` on the laptop to compare the fingerprint and paste the token. Browsers must download `/v1/tls/ca.pem` and import it as a trusted CA (Firefox, GNOME, Android and iOS each have their own steps) — [docs/install.md:104-114](docs/install.md)
- Multi-user and seats add more admin commands: `hostd-admin user add alice [--port]`, `hostd-admin add seats --user screen`, `hostd-admin seats add screen 7`, and `hostctl context` for logins with a name — [docs/install.md:64-98](docs/install.md)
- The assignment names `deploy/setup.go`, but no such file exists. Setup logic is in `deploy/install.go` (1324 lines, the largest file in deploy/), `deploy/addons.go` (708), `deploy/users.go` (308), `deploy/admin.go`, `deploy/update.go` and `deploy/uninstall.go` (from `wc -l deploy/*.go`)
- In plan.md, "Needs the user" still lists the shell on core needing `sudo hostd-admin prepare` for Qt packages, and `hostd-admin user add` "still runs the whole install from root" — [plan.md:23,41](plan.md)

### Inferences
- The concepts a newcomer must learn before a first app runs: admin vs screen user, `install.sh` vs `hostd-setup` vs `hostd-admin` vs `hostctl`, add-ons (user vs root), tokens with scopes, CA pinning, lingering, and (for services) secrets and resources. That is roughly 10 concepts.
- The split is good for security but leaks into the UX. A single `install.sh` that detects root and does both phases, with clear output about which phase runs, would cut it to one command. The README/install.md disagreement over `sudo hostd-setup add` vs `sudo hostd-admin add` is a concrete doc bug.

### Gaps
- I did not run the installer, so I have no timing or interactive-prompt count. `make test-e2e` (VM, about 10 minutes per plan.md:25) exists but was not run.

## 2. How apps and add-ons are defined; how many places must be touched to add an app

### Takeaway
An app on its own is one TOML file in `~/.config/hostd/apps/` and is picked up within a second: this is hostd's best extension point. A packaged app (an add-on) needs 4-5 files in the repo, edits to two hard-coded test lists, and a new signed build of `hostd-setup`, because add-ons are embedded in the binary with Go `embed`. Users cannot drop in their own add-on.

### Cited Findings
- App files: `~/.config/hostd/apps/<id>.toml`, where the file name is the ID. "A new or changed file is picked up within a second". Rejected files are listed with the reason, and the last good version stays in use — [docs/apps.md:3](docs/apps.md); the apps module watches the folder with fsnotify and a 500 ms debounce — [modules/apps/module.go:20,52](modules/apps/module.go)
- 6 runner types: `exec`, `process`, `flatpak`, `url`, `docker`, `compose` (the compose file is given relative to the app file) — [docs/apps.md:57-66](docs/apps.md). Backends are wired in [modules/apps/builtin.go](modules/apps/builtin.go): exec (systemd units), docker and compose (through the rootless Podman socket, `podman.DefaultEngineSocket`)
- An app file has 20+ keys/sections: `name icon runner surface extends env args restart autostart requires hidden under launcher tile banner details folder [instance] [window] [audio] [status] [health] [match] [[actions]] [source]` — [docs/apps.md:32-55](docs/apps.md)
- The compose runner sets `DOCKER_HOST` to the Podman socket, exports app `env` and instance env as variables for `${VAR}` in the file, and runs `podman compose -p <project> -f <file> up -d --remove-orphans`. It uses `podman compose` when podman is on PATH, else `docker compose` — [modules/apps/runner/podman/compose.go:71-120](modules/apps/runner/podman/compose.go). Stop stops and removes the project's containers, and named volumes stay — [compose.go:138-153](modules/apps/runner/podman/compose.go)
- Add-on manifest fields: `description needs root packages purge flathub flatpak_update flatpaks resources kernel_modules files on_change user_units user_start rescan keeps hook builtin` — [deploy/addons/README.md:5-42](deploy/addons/README.md). Hooks are bash scripts that define `addon_install`/`addon_remove`, with helpers from `lib.sh` — [README.md:46-59](deploy/addons/README.md)
- Add-ons are compiled into hostd-setup: `LoadAddon` and `AddonNames` read only from the `embedded` FS — [deploy/addons.go:75-76,143-148](deploy/addons.go); "hostd-setup carries them (they are built into it)" — [deploy/addons/README.md:3](deploy/addons/README.md)
- The jupyter add-on (new, untracked) is 4 files: `addon.toml` (16 lines), `apps/jupyter.toml` (13), `compose.yaml` (21), `Containerfile` (4) — [deploy/addons/jupyter/](deploy/addons/jupyter/). It also needed two edits to hard-coded lists in `deploy/addons_test.go`: the name list in `TestAddonsLoad` (line 18) and the privilege map in `TestAddonPrivilege` (line 96) — `git diff deploy/addons_test.go`
- The jupyter app ships the compose file twice: as `files` copied to `~/.config/hostd/apps/jupyter/compose.yaml` and `Containerfile`, and as a `resources` app file pointing at `jupyter/compose.yaml` — [deploy/addons/jupyter/addon.toml:10-14](deploy/addons/jupyter/addon.toml); [apps/jupyter.toml:6](deploy/addons/jupyter/apps/jupyter.toml)
- jupyter says `root = false` but `needs = ["compose"]`, and the compose add-on is root because it installs a Debian package (`packages = ["podman-compose"]`) — [deploy/addons/compose/addon.toml:4](deploy/addons/compose/addon.toml); `TestAddonPrivilege` lists `"compose": true, "jupyter": false` — [deploy/addons_test.go:96](deploy/addons_test.go). So installing the "user" add-on jupyter first needs an admin to run `sudo hostd-admin add compose`
- The Steam add-on is larger: addon.toml (22 lines), apps/steam.toml, hook.sh (VRAM limit), `hostd-steam-games` (a Python script of about 250 lines that writes one app file per game), its tests, and three systemd user units (`.service`, `.path`, `.timer`) — [deploy/addons/steam/addon.toml](deploy/addons/steam/addon.toml); `ls deploy/addons/steam`
- plan.md calls Steam's game list a stopgap: "Steam's game list is a Python script with systemd path/timer units (should be an external module)" — [plan.md:41](plan.md)
- plan.md is out of date about jupyter: "Jupyter and Pterodactyl were removed (git history)" — [plan.md:41](plan.md), while `deploy/addons/jupyter/` has just been re-added
- `autostart = true` starts an app only "when hostd starts". `autostart()` runs once, from `Start` — [modules/apps/instances.go:282-312](modules/apps/instances.go); [modules/apps/module.go:170](modules/apps/module.go). So an add-on that installs an autostart app does not start it until hostd restarts or someone opens it
- docs/extending.md has a table of 13 ways to extend hostd: app file, scene, rule, script, external module, built-in Go module, kind, `hostctl new module`, facet, runner, user add-on, root add-on, client — [docs/extending.md:20-34](docs/extending.md)

### Inferences
- Counting files touched, a packaged compose app needs: the add-on folder (addon.toml, app TOML, compose.yaml, optional Containerfile), 2 test lists, a release build, then `hostd-admin add compose` (root) plus `hostd-setup add jupyter` plus `hostctl secret set jupyter-token`, and a hostd restart or `hostctl open` for autostart. That is 5 repo edits and 3-4 commands on the machine.
- Hard-coded add-on name lists in tests mean every new add-on has to edit Go test code, which is friction with no safety gain.
- Since add-ons are embedded, third parties cannot ship one. Supporting a `~/.config/hostd/addons/<name>/addon.toml` search path, or a git URL, would be the main extensibility win. For user-level apps, an "app bundle" folder (app TOML plus compose file beside it) already works without add-ons, so most of the add-on machinery is only needed for root steps.

### Gaps
- I did not trace how `rescan = true` interacts with the fsnotify watcher (the README says resources are "followed by hostd (no rescan)").

## 3. Root causes of the friction observed on "core"

### Takeaway
Most of the observed problems come from gaps between hostd and the container, TLS and secrets layers it sits on. hostd does not handle network readiness, does not see container health, does not generate or show secrets, and keeps its TLS CA for its own API only. Two problems are hostd bugs that can be traced in code: the shell can drop a menu refresh, and Steam actions launch without `-gamepadui`.

### Cited Findings
**(1) Rootless Podman/pasta created before the LAN route existed**
- `hostd.service` is a user unit with `WantedBy=default.target`, `Type=notify` and no network ordering — [deploy/files/systemd/hostd.service](deploy/files/systemd/hostd.service). Only `hostd-update.service` has `After=/Wants=network-online.target` — [deploy/files/systemd/user/hostd-update.service:7-8](deploy/files/systemd/user/hostd-update.service)
- At start, hostd autostarts every `autostart = true` app (jupyter sets it — [deploy/addons/jupyter/apps/jupyter.toml:8](deploy/addons/jupyter/apps/jupyter.toml)) through `app.open` — [modules/apps/instances.go:285-312](modules/apps/instances.go). The compose runner then runs `podman compose up -d` at once — [compose.go:113](modules/apps/runner/podman/compose.go)
- No code in `modules/apps/runner/podman/` checks network, DNS or pasta (grep for `pasta|slirp|network|dns` finds nothing relevant; the only hit is an engine teardown comment at [docker.go:157](modules/apps/runner/podman/docker.go))

**(2) Compose healthcheck shown as "unhealthy" while serving**
- hostd's own health check is separate from the container's: `[health] http/tcp` in the app file, with a 3-strikes rule and `instance.unhealthy` events — [modules/apps/health.go:19-23](modules/apps/health.go). hostd's container model has no health field (`ContainerInfo{ID, Name, Labels, Running, Restarting, Status, ExitCode, PID, Started}`) — [docker.go:44-54](modules/apps/runner/podman/docker.go). So podman's own "unhealthy" state is invisible to hostd and the menu, and hostd cannot warn about it
- The shipped jupyter compose.yaml has no healthcheck at all, and relies on hostd's `[health] http = ".../api", start = "600s"` — [deploy/addons/jupyter/compose.yaml](deploy/addons/jupyter/compose.yaml); [apps/jupyter.toml:11-13](deploy/addons/jupyter/apps/jupyter.toml)

**(3) HTTPS set up by hand (own CA, nginx, sudo, browser import)**
- hostd already has a name-constrained CA, created at first start, that issues leaf certificates for the host name, `<host>.local` and private IPs and renews them when addresses change — [internal/tlsca/tlsca.go:98-250](internal/tlsca/tlsca.go) (`Open`, `Refresh`, `want`, `permitsName`, `issue`); [docs/security.md "On the network"](docs/security.md)
- That CA serves only hostd's API on :7300. The deploy module's reverse proxy for services is plain `net/http` and `httputil.ReverseProxy` per public port, with no TLS — [modules/deploy/proxy.go:1-35](modules/deploy/proxy.go). Compose and docker apps publish raw ports (`"${JUPYTER_PORT:-8888}:8888"` — [compose.yaml:13](deploy/addons/jupyter/compose.yaml))

**(4) A new app missing from the menu until hostd-shell restarted, while the status counter updated**
- The apps module emits `app.catalog.changed` on any catalog diff — [modules/apps/module.go:285-289](modules/apps/module.go); [contract/apps.go:79](contract/apps.go). The shell maps the `app.` prefix to refetching `/v1/apps` — [deploy/files/shell/hostd_shell/core/store.py:18](deploy/files/shell/hostd_shell/core/store.py)
- The status strip and the menu list consume the same `/v1/apps` answer by two different paths. The strip is a watcher, refetched at once by `refresh_watched` — [shell.py:54-55](deploy/files/shell/hostd_shell/shell.py); [core/loader.py:158-159,177-182](deploy/files/shell/hostd_shell/core/loader.py). The list is refreshed after a 100 ms debounce through `Menu._refresh_pending` — [ui/menu.py:57,389-401](deploy/files/shell/hostd_shell/ui/menu.py)
- `_refresh_pending` skips the current category while an options panel or question is open (`busy`), and then calls `self.pending.clear()` unconditionally (lines 396-401). The skipped category's refresh is dropped, and nothing re-queues it. It is rebuilt only by a later event, a poll while the event stream is down (`_poll`), or `setMenuActive(True)` when the window regains focus — [ui/menu.py:380-384,396-406](deploy/files/shell/hostd_shell/ui/menu.py)
- `Loader.refresh` returns at once for a key not in `nav.rows` — [core/loader.py:72-73](deploy/files/shell/hostd_shell/core/loader.py). `_refresh_pending` also refreshes only `c in self.nav.rows` — [ui/menu.py:398](deploy/files/shell/hostd_shell/ui/menu.py)
- A second candidate is an in-flight race: `refresh_watched` does not re-ask a path that is already in flight (`if path not in self._inflight`), and `_want` attaches new jobs to the in-flight request — [core/loader.py:105-111,180-182](deploy/files/shell/hostd_shell/core/loader.py). An answer computed before the change still clears the stale mark — [core/store.py:52-54](deploy/files/shell/hostd_shell/core/store.py)

**(5) The per-app token was hard to find; secrets are not surfaced**
- Secrets are write-only by design. The actions are `secret.set` and `secret.remove` — [modules/apps/actions.go:105-108](modules/apps/actions.go). The read returns names only (`readSecrets` → `SecretList{Secrets: names}`) — [modules/apps/secrets.go:56-59](modules/apps/secrets.go). There is no get, reveal or generate action, and no secret appears anywhere in the shell (grep for `secret` in `deploy/files/shell/hostd_shell/*.py` finds nothing)
- The jupyter add-on does not create the token. The user must run `hostctl secret set jupyter-token` before the app can start, and that instruction is only in comments — [deploy/addons/jupyter/addon.toml:5-6](deploy/addons/jupyter/addon.toml); [apps/jupyter.toml:3-4](deploy/addons/jupyter/apps/jupyter.toml). A missing secret fails at start with `"%s needs the secret %q (%s): hostctl secret set %s"` — [modules/apps/secrets.go:86](modules/apps/secrets.go)
- Storage: one 0600 file per secret in `~/.config/hostd/secrets/`, unencrypted — [docs/services.md:55-63](docs/services.md); [internal/secrets/secrets.go](internal/secrets/secrets.go) (78 lines)

**(6) Steam games opened Steam's desktop mode slowly**
- `hostd-steam-games` generated `["flatpak","run","com.valvesoftware.Steam","steam://rungameid/N"]`. The uncommitted fix adds `-gamepadui` — `git diff deploy/addons/steam/hostd-steam-games` (line 187-188); the test was updated at [test_steam_games.py:61](deploy/addons/steam/test_steam_games.py)
- Steam's own app does pass `-gamepadui` — [deploy/addons/steam/apps/steam.toml:13](deploy/addons/steam/apps/steam.toml). But its `[[actions]]` "Downloads" and "Settings" still run `flatpak run com.valvesoftware.Steam steam://open/...` without `-gamepadui` — [steam.toml:24-32](deploy/addons/steam/apps/steam.toml)

**(7) hostd's API on :7300 is HTTPS-only with tokens**
- "HTTPS with the machine's own CA, always, unless tls = false and insecure_http = true" — [docs/config.md:48-49](docs/config.md). Plain HTTP on the port redirects to HTTPS. Without a token only the docs can be read — [docs/security.md](docs/security.md); [docs/install.md:32](docs/install.md)
- Local clients (the menu, hostctl on the machine) use the unix socket `$XDG_RUNTIME_DIR/hostd.sock` (0600, plain HTTP) — [docs/security.md](docs/security.md)

### Inferences
- (1) is outside hostd's code, but hostd sets the timing. Pasta-based rootless networking takes the host's routes and DNS when the rootless network namespace is first set up, and hostd's boot-time autostart can be that first setup. A user unit cannot order itself after the system's `network-online.target`, so a fix needs an explicit wait (for a default route or DNS) before autostarting container apps, or a probe that restarts the netns. Pasta's snapshot behaviour is from general Podman knowledge and was not verified from a source in this session.
- (2) The CMD-array-to-`/bin/sh` failure is podman-compose's translation of compose healthchecks into podman `--health-cmd`. hostd passes the compose file through unchanged and never reads container health, so the "unhealthy" state and hostd's view disagree silently. Options: document "use hostd's `[health]`, not compose healthchecks", or lint compose files, or show podman's health in `hostctl ps`. The podman-compose specifics are inference, not verified in this session.
- (3) hostd could reuse `tlsca` to terminate TLS for apps, for example an `[expose] https = 8888` key or a gateway (plan.md:31 already plans "a `gateway` module for deploy's proxy and webhooks"). That would replace hand-made CA plus nginx plus sudo, and needs one CA import per browser instead of two.
- (4) The busy-drop in `_refresh_pending` is the most concrete code-level cause I found. Whether it explains the exact observation on core is unconfirmed. Plan.md:31 lists "the shell's `Shell` split, updated by events, the app tree from a daemon read" as next work, which suggests the author knows the event-driven refresh is fragile.
- (5) An add-on-level `secrets = [{name="jupyter-token", generate=true}]` plus a `hostctl secret show` (admin scope) or a "Copy link with token" row on the app's menu/status page would fix discoverability.
- (6) Apart from the steam.toml actions, the fix is in the uncommitted diff.

### Gaps
- I could not see core's actual compose file with the broken healthcheck (it is not in the repo), nor podman/pasta versions. The menu bug was not reproduced; the two candidates are from reading code only.

## 4. Size and complexity

### Takeaway
The repo has about 64k lines of Go, 9.9k of Python and 2k of QML. The largest areas are internal/ (14k), modules/apps (10.5k, of which 6.2k non-test), the shell (8.1k) and deploy Go (6.2k). There are 15 docs pages (1,601 lines), and a user may edit about 10 kinds of config file.

### Cited Findings
- Totals (`git ls-files` + `wc -l`): Go 64,361, Python 9,904, QML 2,002. Git history: 304 commits since 2026-10-06, 136 of them since 2026-11-01. 23 commits on 2026-11-24 alone (the decoupling work in plan.md:27-33)
- Lines per area (all / non-test, .go .py .qml .sh):

  | Area | All lines | Non-test lines |
  | --- | --- | --- |
  | modules/apps | 10,470 | 6,227 |
  | modules/display | 6,403 | 3,535 |
  | modules/deploy | 3,188 | 2,055 |
  | modules/audio | 2,898 | 1,653 |
  | modules/automation | 2,281 | 1,181 |
  | internal (25 packages) | 13,950 | 8,766 |
  | sdk | 4,414 | 2,924 |
  | cmd (hostd, hostctl, hostd-admin, hostd-setup) | 5,001 | 3,562 |
  | deploy/*.go (installer) | 6,248 | 3,753 |
  | deploy/addons (scripts) | 917 | 513 |
  | deploy/files/shell (PySide6/QML) | 8,141 | 6,414 |
  | test/ | 3,258 | 1,150 |

  The shell's Python package `hostd_shell` is 4,412 lines across 30 files after the four-phase "Shell redo" (commits 2e437b8..6f6dae1).
- The compose runner is small (221 lines), next to docker.go (502), units/exec.go (439) and units/handoff.go (184) — `wc -l modules/apps/runner/*/*.go`
- 15 docs pages (api, apps, automation, cli, config, design, extending, index, install, modules, protocol, resources, security, services, plus openapi.json), 1,601 lines in total. README 115, plan.md 48 — `wc -l docs/*.md`
- Files a user may edit: `~/.config/hostd/hostd.toml`, `hostd.d/*.toml` drop-ins — [docs/config.md:3,61-80](docs/config.md); `apps/*.toml` (plus compose files beside them); `scenes/`, `rules/`, `scripts/`, `modules/*.toml` — [docs/resources.md:5](docs/resources.md); `menu.toml` (tabs) — [deploy/files/shell/hostd_shell/menu.py:1-30](deploy/files/shell/hostd_shell/menu.py); `ui.toml` (background) — [docs/design.md:111](docs/design.md); `update.conf` (shell-style `CHANNEL=`/`APPLY=`, not TOML) — [docs/install.md:147-152](docs/install.md); `secrets/*`; hostctl's saved logins and contexts. Add-on-managed resource files carry a "# Managed by hostd's ... add-on" line that you delete to keep your edits — [deploy/addons/README.md:20-23](deploy/addons/README.md)
- A changed `modules/<name>.toml` takes effect only at the next hostd start — [plan.md:46](plan.md)

### Inferences
- About 3.7k lines of installer Go plus three CLIs for one product is heavy compared with the apps runtime. Folding `hostd-admin`/`hostd-setup` into `hostctl` subcommands (or one `hostd` binary with subcommands) would cut the number of concepts.
- update.conf being shell-format while every other file is TOML is a small inconsistency.

### Gaps
- Non-test counts treat any `test_*` Python file as a test. QML and Go test data are included in the "all" counts.

## 5. What plan.md says about direction

### Takeaway
plan.md (updated 2026-11-13, with a 2026-11-24 decoupling section) points toward more internal modularity: plug-in runners, external modules, a gateway module, a generated Go client and one Python package. It does not mention simplifying install or packaging apps, and it is out of date in places.

### Cited Findings
- Current status: generic core, modules, resources, manifest-driven hostctl, signed auto-updates; released v0.2.0 on 2026-11-12; add-ons listed (without jupyter) — [plan.md:5-11](plan.md)
- The shell is PySide6/Qt Quick, with a token-generated `Theme.qml` and a heavy test suite (`make test-shell`: layout at three sizes, golden images, contrast, qmllint, live Wayland) — [plan.md:13-15](plan.md)
- Screen sharing was tried and dropped (Sunshine, UxPlay, scrcpy, RDP...) — [plan.md:17-19](plan.md)
- "Next, in order": external modules with kinds and facets; `config.follow` into core; an `input` module split from display; split `apps/instances.go`, **runners as plug-ins**, **a `gateway` module for deploy's proxy and webhooks**; a public Go client from `docs/openapi.json`; one Python `hostd` package; the shell's `Shell` split, updated by events, the app tree from a daemon read — [plan.md:31](plan.md)
- Code not done: an instance-lifecycle state machine with timeouts on every edge; Steam's game list as an external module; `hostd-admin user add` still runs the whole install from root — [plan.md:35-41](plan.md)
- Known limits: per-keyboard bindings are impossible, module config is read only at start, controller slot loss — [plan.md:43-48](plan.md)

### Inferences
- The roadmap is architecture-first. The friction seen on core (network readiness, TLS for apps, secret UX, autostart on add, menu refresh) is not on it, except indirectly through the "gateway module" and "updated by events". Those items would be natural additions.

### Gaps
- None beyond plan.md's staleness (jupyter, add-on list).

## Appendix: what is already good and should be kept
(Placed here as findings within the scope above.)
- One-file apps with hot reload, validation and a last-good fallback — [docs/apps.md:3](docs/apps.md)
- Instances in their own systemd units or containers, so stopping hostd never stops apps, and apps are re-adopted after a restart (`Adopt`) — [docs/apps.md:68](docs/apps.md); [compose.go:155](modules/apps/runner/podman/compose.go)
- Idempotent, declarative add-ons ("checked first and changed only if it differs") — [deploy/addons/README.md:44](deploy/addons/README.md)
- Signed builds, a timer-driven update with `APPLY=auto|notify|manual`, automatic rollback after 3 failed starts, with state restored — [docs/install.md:143-170](docs/install.md); [deploy/files/systemd/hostd.service](deploy/files/systemd/hostd.service) (`StartLimitBurst=3`, `OnFailure=hostd-rollback.service`)
- No root daemon; a name-constrained CA (cannot vouch for other sites); hashed tokens with scopes; an audit trail — [docs/security.md](docs/security.md)
- Generated manifests, routes, CLI and OpenAPI from typed Go action tables (`kit.Actions`) — [docs/extending.md:36-43](docs/extending.md); [plan.md:29](plan.md)
- The service status page protocol (a small JSON document any service can serve) — [docs/apps.md:72-81](docs/apps.md)
- The Qt-free, testable shell core (store, loader, nav) — [deploy/files/shell/hostd_shell/core/](deploy/files/shell/hostd_shell/core/)
