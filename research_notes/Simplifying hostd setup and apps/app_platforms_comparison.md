# How home-server platforms package, install and integrate apps (CasaOS/ZimaOS, umbrelOS, Cosmos, YunoHost, Home Assistant apps, Runtipi, Unraid/Portainer/Dockge), and what hostd could adopt

Research date: 2026-12-18. 16 tool calls. Primary sources: official repos and docs. Secondary sources: 2026 comparison articles. Anything taken from background knowledge and not fetched in this session goes under Gaps or is marked "(unverified)".

## Q1: What is each platform's app manifest format?

### Takeaway
There are two families. The first is a Docker Compose file plus a metadata manifest: Umbrel (umbrel-app.yml + docker-compose.yml + exports.sh + hooks), CasaOS (an `x-casaos` extension inside the compose file), Cosmos (cosmos-compose JSON with an installer form, templated placeholders and `routes`), and Runtipi (config.json `form_fields` + compose). The second is a native or declarative manifest: YunoHost (manifest.toml v2, where declared **resources** are provisioned and deprovisioned automatically) and Home Assistant apps (config.yaml with an `options`/`schema` UI form, `ingress`, `watchdog`, `startup`, `services`, `backup`). hostd's addon.toml + hook scripts is closest to Umbrel's model. The most useful ideas to borrow are YunoHost's "resources" (system declares, platform provisions) and HA's typed options schema, which generates a form automatically.

### Cited Findings

**Home Assistant: config.yaml (the docs now say "app" instead of "add-on")**
- The reference now uses the term "app" in place of "add-on". Old names such as the `addons`/`addon_config` mount types still work, with a warning. The docs have moved to contributors.home-assistant.io/apps. — [HA app config reference](https://contributors.home-assistant.io/apps/reference/configuration/)
- Required keys: `name`, `version` (also the image tag when `image` is set), `slug`, `description`, `arch` (armhf/armv7/i386 are deprecated). — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- Behaviour keys:
  - `startup`: one of `initialize|system|services|application|once`. The old `before`/`after` map to `services`/`application`.
  - `boot`: `auto|manual|manual_only`.
  - `timeout`: 10–300 s before the container is killed on stop.
  - `breaking_versions`: versions that auto-update will never install or cross.
  - `stage`: stable/experimental/deprecated.
  - `homeassistant`: minimum Core version, for example `2026.10.0`.
  — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- `options` holds defaults and `schema` holds types, for example `log_level: list(debug|info)`. Together they drive validation and the UI form. — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- Network keys:
  - `ports` (host port `null` means off by default) and `ports_description`.
  - `webui: "http://[HOST]:[PORT:8080]/"`.
  - `watchdog: "http://[HOST]:[PORT:8080]/health"`. Supports http/https/tcp. Any HTTP response below 300 counts as healthy. `[PROTO:option]` switches between http and https based on a boolean option.
  — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- Ingress keys:
  - `ingress: true`, `ingress_port` (0 picks a free port in 62000–65500), `ingress_entry`, `ingress_stream` (for large uploads).
  - `panel_icon` (mdi:*), `panel_title`, `panel_admin`.
  — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- `map` mounts typed folders: `homeassistant_config, app_config, ssl, share, media, backup, data`. Each is read-only by default. — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- Hardware and privilege flags are declared one by one: `devices`, `usb`, `gpio`, `video`, `audio`, `privileged: [NET_ADMIN]`, `host_network`, `host_dbus`, `full_access`, `apparmor`. — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- `services: [mqtt:need]` uses the roles provide/want/need. `discovery: [adguard]` sends auto-discovery to integrations. — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- `backup: hot|cold`, `backup_pre`/`backup_post` commands, and `backup_exclude` globs. — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- API access: `homeassistant_api`, `hassio_api` + `hassio_role`, `auth_api` (check credentials against HA users). — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)

**Umbrel: umbrel-app.yml + docker-compose.yml + exports.sh + hooks**
- Store layout: "Each top-level folder is one app." Developers who self-host an app may open a pull request directly; users should request apps instead. Each app should have a browser-usable next step after install (web UI, setup flow, login or status page). — [umbrel-apps README](https://github.com/getumbrel/umbrel-apps/blob/master/README.md)
- Packaging guidance now lives in repo-local agent skills (`.agents/skills/umbrel-package-app`, `umbrel-update-app`, `umbrel-test-app`, `umbrel-develop-app`), linked from AGENTS.md. — [AGENTS.md](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/AGENTS.md)
- Manifest:
  - Field order: `manifestVersion` (default `1`), `id`, `storage` (`dataRoot: data`), `category`, `name`, `version`, …
  - `port` is the host-facing URL port. `APP_PORT` in compose is the container port.
  - `version` must be the upstream version or a short commit SHA, never `latest`.
  - `dependencies:` lists only other Umbrel apps, never the app's own Postgres or Redis.
  — [umbrel-package-app skill](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- Compose: an `app_proxy` service that has environment only. `APP_HOST: <app-id>_<service>_1`, `APP_PORT: <internal port>`. Umbrel auth is on by default (`PROXY_AUTH_ADD`). `PROXY_AUTH_WHITELIST` is for narrow paths only. Long-running services use `restart: on-failure`. — [umbrel-package-app skill](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- Data: bind mounts under `${APP_DATA_DIR}/data/...`. No named volumes for durable state. umbrelOS pre-creates each mounted `data/` path as a directory, so a single-file mount breaks the app. Empty directories are committed with `.gitkeep`. — [same](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- Hooks:
  - Available: `pre-install, post-install, pre-start, post-start, pre-stop, post-stop, pre-update, post-update`.
  - "Most hook work should be a `pre-start` hook."
  - Hook failures do *not* stop the lifecycle, so required setup must not live only in a hook.
  - `exports.sh` must not run Docker commands or create directories.
  — [same](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- Abbreviated sketch:
  ```yaml
  # docker-compose.yml
  services:
    app_proxy:
      environment:
        APP_HOST: myapp_web_1
        APP_PORT: "8080"
    web:
      image: org/app:1.2.3@sha256:...
      restart: on-failure
      volumes: ["${APP_DATA_DIR}/data/config:/config"]
  ```

**CasaOS / ZimaOS: compose with an `x-casaos` extension (real example: Jellyfin, updated 2026-10-09)**
- Service-level `x-casaos` gives localized descriptions for each `envs`, `ports` and `volumes` entry. These are UI labels only. — [CasaOS-AppStore Jellyfin](https://raw.githubusercontent.com/IceWhaleTech/CasaOS-AppStore/main/Apps/Jellyfin/docker-compose.yml)
- Top-level `x-casaos` fields:
  - `id: org.icewhale.jellyfin`, `architectures`, `main: jellyfin` (main service), `category`, `author`, `developer`.
  - `icon`, `screenshot_link`, `thumbnail`, localized `title`/`tagline`/`description`.
  - `tips`, `index: /` (web UI path), `port_map: "8097"` (web UI host port), `version`, `update_at`, `release_notes`, `website/repo/support/docs`.
  — [same](https://raw.githubusercontent.com/IceWhaleTech/CasaOS-AppStore/main/Apps/Jellyfin/docker-compose.yml)
- The platform substitutes variables: `$PUID`, `$PGID`, `$TZ`, `$AppID`. Data goes to `/DATA/AppData/$AppID/...`. Media is mounted from `/DATA/Media`. The service uses `network_mode: bridge`, published host ports offset to avoid clashes (8096→8097), and `restart: unless-stopped`. — [same](https://raw.githubusercontent.com/IceWhaleTech/CasaOS-AppStore/main/Apps/Jellyfin/docker-compose.yml)
- Abbreviated:
  ```yaml
  services:
    jellyfin:
      image: linuxserver/jellyfin:12.2ubu2604-ls53
      ports: [{target: 8096, published: "8097", protocol: tcp}]
      volumes: [{type: bind, source: /DATA/AppData/$AppID/config, target: /config}]
      x-casaos:
        ports: [{container: "8096", description: {en_US: WebUI HTTP Port}}]
  x-casaos:
    id: org.icewhale.jellyfin
    main: jellyfin
    index: /
    port_map: "8097"
    category: Media
  ```

**Cosmos Cloud: cosmos-compose JSON (a derivative of docker-compose) templated by "Whiskers"**
- Cosmos-Compose is "a derivative of Docker-Compose". It has services, volumes and networks, and each service carries a `routes` list that configures the reverse proxy. Cosmos does not create Docker links; it creates a shared network instead. — [Cosmos-Compose docs](https://cosmos-cloud.io/docs/cosmos-compose/)
- Real market example (Vaultwarden):
  - Installer and templating:
    - A `cosmos-installer` form with typed fields (text, password, select) and `minVersion: 0.8.0`.
    - Placeholders: `{ServiceName}`, `{Hostnames.<svc>.<svc>.host}`, `{Passwords.0}` (generated secret used for `ADMIN_TOKEN`), and `{Context.FIELD}` for form values.
  - Labels:
    - `cosmos-persistent-env: ADMIN_TOKEN` keeps the generated value across updates.
    - `cosmos-force-network-secured: true` isolates the app's network.
    - `cosmos-auto-update: true` and `cosmos-icon`.
  - Route: `useHost`, target `http://{ServiceName}:80`, mode `SERVAPP`, throttle, block bots, SmartShield on.
  - Note: the image is `vaultwarden/server:latest`, i.e. unpinned.
  — [cosmos-servapps-official Vaultwarden](https://raw.githubusercontent.com/azukaar/cosmos-servapps-official/master/servapps/Vaultwarden/cosmos-compose.json)

**YunoHost: manifest.toml v2 (native Debian, no containers)**
- `packaging_format = 2`, `id`, `name`, localized `description`, `version = "1.0~ynh1"`, `maintainers`. — [example_ynh manifest](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)
- `[upstream]` holds license, website, demo, code, optional `cpe` (for CVE tracking) and `fund`. — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)
- `[integration]` holds `yunohost = ">= 12.1.17"`, `helpers_version = "2.1"`, `architectures`, `multi_instance`, `ldap`, `sso`, `disk`, `ram.build`, `ram.runtime`. — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)
- `[install]` questions are typed (`domain`, `path`, `group` → `init_main_permission`, `select`, `user`, `password`) with localized `ask`/`help`. — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)
- `[resources]` are provisioned on install and deprovisioned on removal:
  - `sources.main` (url + sha256 + `autoupdate.strategy = "latest_github_tag"`).
  - `system_user`, `install_dir` (/var/www/$app), `data_dir` (/home/yunohost.app/$app).
  - `permissions` (`main.url = "/"`, SSOwat).
  - `ports` (picks a free random port, stored as `$port`).
  - `apt` (packages), `database` (`type = "mysql"`, which generates `$db_user/$db_name/$db_pwd`).
  — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)

**Runtipi: config.json + docker-compose (or "dynamic compose")**
- The `form_fields` array has types including `password` and `random`. `random` generates a value: `min` sets the length and `encoding` is base64 or hex. The value is exposed through `env_variable` for `${VAR}` substitution in compose. — [Runtipi config.json reference](https://runtipi.io/docs/reference/config-json)
- Gotcha: secrets are written unquoted to app.env and compose interpolates `$`, so a `$` or `#` in a generated secret can truncate it. — [ngurmen/runtipi-appstore](https://github.com/ngurmen/runtipi-appstore)

### Inferences
- Every compose-based platform adds the same small set of fields on top of compose:
  - identity: id, version, icon, category, description;
  - the "main" service and web UI port/path;
  - per-field UI labels;
  - generated secrets;
  - a data root;
  - optional hooks.

  hostd's addon.toml could add exactly these fields and keep the Podman compose file unmodified. CasaOS's `main`/`index`/`port_map` and Umbrel's `port` + `app_proxy` are the minimal pattern.
- YunoHost's "resources" idea fits a Go daemon well. Declarations such as `data_dir`, `port` (auto-allocated), `secret` (generated, persisted), `user` and `flatpak` would be provisioned by hostd and deprovisioned on uninstall, which replaces imperative hook scripts for common cases.
- HA's `options` + `schema` gives hostd a typed form that can be rendered on the TV menu without per-app UI code. Its `watchdog` URL gives a standard health check.

### Gaps
- I did not fetch a full umbrel-app.yml example, the `umbrel-app-store.yml` format, or the Runtipi `dynamic-compose` reference page.
- I did not verify Unraid Community Apps' XML template format (`<Container>` with `<Config Type="Port|Path|Variable">` elements; unverified, from background knowledge).
- I did not fetch the full Cosmos market index format (servapps.json).

## Q2: How is an app's web UI exposed? Reverse proxy, ingress, automatic HTTPS and LAN-only HTTPS

### Takeaway
There are three models:
1. **Port on host + "Open" button**: CasaOS (`port_map` + `index`). No proxy and no built-in HTTPS.
2. **Platform proxy in front of each app**: Umbrel's `app_proxy` adds auth. Cosmos routes give per-app hostnames, Let's Encrypt and SmartShield. YunoHost serves domain + path through nginx and SSOwat.
3. **Ingress through the central dashboard**: Home Assistant serves the app inside its own authenticated UI, with no extra ports.

For LAN-only HTTPS, umbrelOS creates a per-device local CA and issues auto-renewing certificates, with a one-time browser warning unless the user installs the CA. Cosmos and YunoHost rely mainly on Let's Encrypt, which needs a public domain.

### Cited Findings
- HA ingress: `ingress: true` "shows the web UI inside Home Assistant". The app listens on `ingress_port`, which can be dynamic and read from the API. `panel_*` keys add a sidebar entry. `webui` defines an "Open Web UI" button for non-ingress apps. — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- Umbrel: every app goes through the `app_proxy` service, with Umbrel login required by default (`PROXY_AUTH_ADD`). Apps are reached at `http://${DEVICE_DOMAIN_NAME}:${APP_PROXY_PORT}` (device `.local` name + per-app port). — [umbrel-package-app skill](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- umbrelOS local HTTPS:
  - "every Umbrel generates its own unique local Certificate Authority (Umbrel Local HTTPS CA)" and issues auto-renewing certificates covering the dashboard and apps.
  - HTTP and HTTPS both work on the LAN.
  - The browser shows a one-time warning unless the CA certificate is downloaded and installed. There is a "Reset certificate" option.
  - Umbrel's own clients pin the certificate.
  — [Umbrel: Accessing your Umbrel over HTTPS](https://umbrel.com/support/basics/accessing-your-umbrel-over-https), [Umbrel for Windows](https://umbrel.com/support/getting-started/umbrel-for-windows)
- Limitations of Umbrel local HTTPS:
  - The MCP endpoint stays on plain HTTP because clients don't trust the self-signed CA. — [Umbrel MCP](https://umbrel.com/support/ai/connecting-ai-agents)
  - Apps cannot yet reuse the system certificate for their own TLS ports (open issue #2278). — [getumbrel/umbrel#2278](https://github.com/getumbrel/umbrel/issues/2278)
- A 2026 comparison says umbrelOS 2.0 (September 2026) added "automatic HTTPS", multi-user, Storage Manager/FailSafe RAID, GPU acceleration and VMs. — [cloudsat comparison](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared). Umbrel's own pages don't name the version that added local HTTPS, so attributing it to 2.0 is unconfirmed.
- Cosmos:
  - "Every app goes through its reverse proxy with automatic HTTPS" using Let's Encrypt. This needs a domain and reachable ports 80/443.
  - Default ports are configurable via `COSMOS_HTTP_PORT`/`COSMOS_HTTPS_PORT`.
  — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared)
  - Per-app hostnames and optional 2FA/SSO in front of apps without a login. — [sumguy, 2026-10](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
- CasaOS: no HTTPS, and the dashboard is plain HTTP. Users add Caddy or Nginx Proxy Manager themselves. — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared), [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
- Umbrel remote access: the mobile app connects locally and falls back to Tailscale when away, with no port forwarding. — [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
- YunoHost: each app is installed on a `domain` + `path` (install questions). `resources.permissions` configures the SSOwat permission for `$domain/$path/`. `resources.ports` picks the internal port for the nginx reverse proxy. — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)

### Inferences
- A TV box is mostly LAN-only, so Umbrel's per-device CA is the most relevant model for hostd. hostd could run one proxy (for example Caddy with an internal CA) that serves `https://box.local/<app>` or `https://<app>.box.local`, and offer CA download through a QR code on the TV screen.
- HA-style ingress is the most "out of the box" model: no ports, auth inherited from the dashboard. The cost is that each app must work under a path prefix or behind the platform's proxy. Subdomains avoid path-prefix breakage but need mDNS or DNS for each name.
- Declaring `web.port` and `web.path` in addon.toml lets hostd's on-screen menu show an "Open" entry, a QR code for phones, and a proxy route, all generated from one place.

### Gaps
- I did not fetch the mechanism of HA ingress (Supervisor proxy, ingress token URL, the requirement that the app only accept connections from the Supervisor IP; unverified).
- I did not fetch how Cosmos handles LAN-only or self-signed certificates, or YunoHost's Let's Encrypt and self-signed fallback (YunoHost uses a self-signed certificate until `cert install` with LE; unverified).
- Unraid, Portainer and Dockge do not provide a reverse proxy themselves (unverified, background knowledge).

## Q3: How are per-app secrets and credentials generated and shown? Single sign-on

### Takeaway
The best pattern is deterministic or generated secrets that the platform persists and shows on the app page. Examples: Umbrel's `APP_PASSWORD`, Cosmos's `{Passwords.N}` + `cosmos-persistent-env`, Runtipi's `random` fields, YunoHost's database resource. For SSO, YunoHost has LDAP + SSOwat, Cosmos has an OpenID provider plus an auth gate in front of apps, Umbrel has proxy auth (its own login in front of every app), and HA has ingress + `auth_api`.

### Cited Findings
- Umbrel:
  - `APP_SEED` = `derive_entropy "app-<app-id>-seed"`. `APP_PASSWORD` = `derive_entropy "app-<app-id>-seed-APP_PASSWORD"`.
  - exports.sh can derive more secrets, e.g. `export APP_EXAMPLE_POSTGRES_PASSWORD="$(derive_entropy "${app_entropy_identifier}-postgres-password")"`.
  - `defaultUsername`/`defaultPassword` "are displayed to the user in Umbrel when non-empty" but do not configure the app.
  - `deterministicPassword: true` shows the per-install `APP_PASSWORD` as the app password, but only if the compose file wires it into the app.
  — [umbrel-package-app skill](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- Cosmos: `{Passwords.0}` generates the Vaultwarden `ADMIN_TOKEN`. The `cosmos-persistent-env` label keeps it stable across updates. — [Vaultwarden cosmos-compose](https://raw.githubusercontent.com/azukaar/cosmos-servapps-official/master/servapps/Vaultwarden/cosmos-compose.json)
- Cosmos auth: users with MFA. "Its authentication server can add MFA and OpenID to apps that lack their own login." — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared). The docs index lists OpenID, Users and Groups & Permissions (Pro) pages. — [Cosmos docs](https://cosmos-cloud.io/docs/)
- Runtipi: a `random` form field generates a secret of length `min` (base64 or hex). — [Runtipi config.json](https://runtipi.io/docs/reference/config-json)
- YunoHost:
  - The `database` resource generates and stores `$db_pwd`.
  - User-entered `password` questions are *not* saved as settings.
  - `[integration] ldap` (whether users log in with YunoHost credentials) is separate from `sso` (whether the portal logs them in automatically).
  - Permission groups: `visitors` = public, `all_users` = private.
  — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)
- HA: `auth_api: true` lets an app check credentials against Home Assistant users. `homeassistant_api` makes the app act as an HA admin. — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- Accounts: CasaOS has a single admin account. umbrelOS has had multi-user since 2.0. — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared)

### Inferences
- For hostd:
  - Derive secrets as HMAC(box-seed, "app-<id>-<name>") so they are reproducible after a reinstall and survive restore.
  - Expose them as env vars to compose, for example `${APP_PASSWORD}`.
  - Mark which secret the menu should display. On a TV, show username/password and a QR code next to "Open".
- A minimal SSO for a LAN TV box is Umbrel-style forward auth at the shared proxy, with per-app opt-out paths for APIs and clients. Full OIDC (Cosmos, Authelia, Authentik) is only worth it if multiple household users matter.

### Gaps
- I found no source for how Umbrel's `derive_entropy` is seeded (presumably a device or user seed; unverified).
- I did not verify YunoHost's newer portal (12.x) or how SSO headers reach apps.

## Q4: How do app stores work? Repos, versioning, updates, one-click install, uninstall with data retention

### Takeaway
All of these stores are git repositories of per-app folders. Third-party stores are added by URL (Umbrel community stores, CasaOS third-party stores, Cosmos market sources, Runtipi custom stores, HA app repositories). Versions are pinned upstream tags. Updates arrive as PRs (or, for YunoHost, through autoupdate bots) and are applied with one click or automatically. HA's `breaking_versions` and YunoHost's `~ynhN` package revisions are the most thoughtful update mechanisms found.

### Cited Findings
- Umbrel:
  - Anyone can host a store, and "Anyone can add your store with a link". "We don't review apps in community app stores."
  - Upstream devs open PRs for new versions. Outdated apps get a package issue.
  — [umbrel-apps README](https://github.com/getumbrel/umbrel-apps/blob/master/README.md)
  - Community store app IDs and folders must start with `<store-id>-`. Icons and gallery images are full URLs.
  - Dependencies cannot be uninstalled while dependents exist.
  — [umbrel-package-app skill](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- HA:
  - `version` is the image tag, and `image` names a prebuilt registry image. Without `image`, the Supervisor builds locally.
  - `breaking_versions` are never auto-installed or crossed.
  - `stage` marks experimental or deprecated apps.
  — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- YunoHost: `version = "1.0~ynh1"` combines the upstream version with the package revision. `resources.sources.main.autoupdate.strategy = "latest_github_tag"` updates url, sha256 and version automatically. sha256 pinning is mandatory. — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)
- Cosmos: market plus compose import plus any container. Apps can be labelled `cosmos-auto-update: true`. The official Vaultwarden entry uses `:latest`. — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared), [Vaultwarden json](https://raw.githubusercontent.com/azukaar/cosmos-servapps-official/master/servapps/Vaultwarden/cosmos-compose.json)
- CasaOS: each app records `version`, `update_at` and localized `release_notes`, and images are pinned (`linuxserver/jellyfin:12.2ubu2604-ls53`). — [CasaOS Jellyfin](https://raw.githubusercontent.com/IceWhaleTech/CasaOS-AppStore/main/Apps/Jellyfin/docker-compose.yml). "Custom Install" accepts pasted compose YAML, which a reviewer calls its best feature. — [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
- Catalog sizes (sources disagree):
  - Umbrel claims 400+ vetted apps (vendor page). Unstore lists Umbrel 100+, YunoHost 400+, Cosmos 100+. — [search summary of Unstore/Umbrel pages](https://unstore.io/discover/best-casaos-alternatives-desktop/), [Umbrel](https://umbrel.com/support/choosing-a-home-server/choosing-a-home-server-os)
  - Cosmos has roughly 80–100 apps. — [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
- Data retention, migration and backup:
  - Umbrel keeps app data in `${UMBREL_ROOT}/app-data/<app-id>`. — [skill](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
  - Migrating CasaOS or Cosmos means exporting the compose file and copying the data directories. umbrelOS takes more manual steps. Cosmos includes Restic-based encrypted incremental backups. — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared)
  - sumguy says Cosmos has *no* native app-data backup, which conflicts with cloudsat. — [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
  - umbrelOS does automatic daily backups to an external drive. — [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
  - YunoHost's data_dir and install_dir resources are removed on uninstall (deprovisioned). — [example_ynh](https://raw.githubusercontent.com/YunoHost/example_ynh/master/manifest.toml)

### Inferences
- hostd could treat a git URL (or a local directory) as an "add-on source", use one folder per add-on, and support a `breaking_versions`-style guard plus an upstream+package version string such as `1.2.3-hostd1`.
- Uninstall should default to keeping `data/` and offer a separate "delete data" option. None of the sources confirm that Umbrel, CasaOS or Cosmos do this cleanly, so this would be a differentiator.

### Gaps
- I could not confirm exact uninstall data-retention behaviour for Umbrel, CasaOS or Cosmos.
- I did not research Unraid Community Apps (template XML, the CA plugin, the "previous apps" reinstall feature) or Portainer/Dockge template formats this session. Dockge is a compose.yaml folder manager with no store (unverified).

## Q5: Health checks, logs and startup ordering after boot. Rootless/rootful networking issues

### Takeaway
HA is the only platform with first-class manifest fields for startup class (`startup`), boot policy (`boot`), stop timeout and an HTTP/TCP `watchdog`. Compose platforms rely on compose `depends_on` + `healthcheck` and restart policies. For Podman specifically, there are well-documented boot problems: rootless units need linger, there is a wait on `podman-user-wait-network-online.service`, "online" can be reported too early so ports are unreachable until a restart, and stale rootless-netns files can be left after unclean shutdowns. Maintainers recommend Quadlet over `podman-restart.service`.

### Cited Findings
- HA:
  - `startup: initialize|system|services|application|once` and `boot: auto|manual|manual_only`.
  - `watchdog` supports http/https/tcp, and an HTTP response below 300 is healthy.
  - `timeout` controls the stop grace period.
  - `services: [mqtt:need]` expresses dependency.
  — [HA](https://contributors.home-assistant.io/apps/reference/configuration/)
- Umbrel: "Use `depends_on` and healthchecks when a service must wait for a database, cache, or init job to be ready". `restart: on-failure` is the default. Inter-app `dependencies:` block uninstall of a required app. — [skill](https://raw.githubusercontent.com/getumbrel/umbrel-apps/master/.agents/skills/umbrel-package-app/SKILL.md)
- Podman boot issues:
  - Rootless Quadlet units start only with lingering (`loginctl enable-linger`). — [golinuxcloud](https://www.golinuxcloud.com/podman-container-stops-after-logout/)
  - Rootless units get `After=podman-user-wait-network-online.service` because user units can't depend on system `network-online.target`. If nothing pulls in network-online.target, startup can stall about 90 s. — [nite07](https://www.nite07.com/en/posts/podman-stuck/), [nixpkgs#498524](https://github.com/nixos/nixpkgs/issues/498524)
  - Podman issue #27976: rootless containers are unreachable on the network after reboot until restarted. A maintainer says network-online isn't reliable and suggests overriding the wait service to check for a default route, or adding a sleep. — [podman#27976](https://github.com/podman-container-tools/podman/issues/27976)
  - A pasta failure when containers autostart through quadlet/systemd. — [podman#22197](https://github.com/podman-container-tools/podman/issues/22197)
  - A stale `rootless-netns` "file exists" error after an unclean boot; deleting rootless-netns and its pid file fixes it. — [podman#25144](https://github.com/podman-container-tools/podman/issues/25144)
  - Maintainers "strongly recommend using quadlet units over the podman-restart.service". The wait-network fix originally covered Quadlet but not podman-restart.service or podman-kube@. — [search summary of podman issues](https://github.com/podman-container-tools/podman/issues/27976)

### Inferences
- hostd, as the supervisor, can own boot ordering explicitly:
  1. Wait for a real default route and DNS, not just network-online.
  2. Clean stale rootless-netns state.
  3. Start add-ons in startup-class order.
  4. Probe each declared `health` URL, HA-watchdog style, and restart on repeated failure.
  5. Show status in the menu's status strip.
- Logs: expose `podman compose logs` / journald per add-on in the menu. None of the sources cover log UX in detail.

### Gaps
- I did not research how umbrelOS, CasaOS or Cosmos order app startup after boot, or their log viewers.

## Q6: What do users and reviewers praise and complain about?

### Takeaway
Reviewers praise one-click polish (Umbrel, CasaOS), transparency and low lock-in (Cosmos: "kill the manager, keep the workloads"), and real accounts, SSO and mail (YunoHost). Complaints: Umbrel is a walled garden that "wants the whole box" and is hard to leave; CasaOS development has stalled (no stable release since 0.4.15 in December 2024, as IceWhale focuses on ZimaOS) and it has no HTTPS or proxy; Cosmos has a smaller catalog, more concepts to learn, a privileged install and a non-OSI licence; YunoHost feels like system administration.

### Cited Findings
- Versions as of November 2026: Cosmos 0.24.0 (Nov 12), umbrelOS 2.0.1 (2.0 in September), CasaOS 0.4.15 (Dec 2024). A 0.4.17 alpha (April 2025) never went stable, and IceWhale is focused on ZimaOS. — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared). Conflict: selfhostable.dev (around mid-2026) called CasaOS the most active of the three. — [selfhostable.dev](https://selfhostable.dev/blog/casaos-vs-umbrel-vs-yunohost-home-server-os-showdown-2026/), via search summary, treat with caution.
- Licences:
  - umbrelOS: PolyForm Noncommercial 1.0.0. Selling preinstalled hardware requires an agreement.
  - Cosmos: Apache-2.0 + Commons Clause + an anti-tampering clause, so not OSI open source.
  - CasaOS: Apache-2.0.
  — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared)
- Cosmos:
  - Praise: runs as a container on your own OS, lowest lock-in ("kill the manager, keep the workloads"), marketplace shows security metadata and resource needs before install.
  - Complaints: catalog of about 80–100 apps, no native backup, install needs `--privileged` plus the Docker socket and root filesystem.
  — [sumguy (May 2026, updated Oct 2026)](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
  - Cosmos warns against installing it via CasaOS, Portainer stacks or Unraid templates. — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared)
- CasaOS:
  - Praise: "it just works and looks nice", about 100 MB RAM overlay, biggest catalog, paste-compose Custom Install.
  - Complaints: stalled development, no reverse proxy, medium lock-in (compose buried in `/var/lib/casaos/`), curl|bash install.
  — [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/), [search summary](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
- Umbrel:
  - Praise: best visual design, polished install, Bitcoin apps preconfigured to work together, daily backups.
  - Complaints: opinionated, "wants the whole box", hardest to leave (compose under `/home/umbrel/umbrel/apps/<app>/`), catalog skews crypto.
  — [sumguy](https://sumguy.com/cosmos-vs-casaos-vs-umbrel/)
  - Support is best-effort on non-Umbrel hardware. — [cloudsat](https://cloudsat.io/learn/casaos-umbrel-cosmos-cloud-compared)
  - Older security criticism (pre-2.0): [getumbrel/umbrel#985 "Umbrel security is absolutely lacking"](https://github.com/getumbrel/umbrel/issues/985). This predates local HTTPS.
- YunoHost: native Debian packages, not Docker. Best for families or teams needing accounts, SSO and mail. "feels more like system administration than a home media dashboard". AGPL-3.0. — [search summary of 2026 comparisons](https://www.pistack.xyz/posts/2026-04-21-casaos-vs-umbrel-vs-yunohost-self-hosted-home-server-os-guide-2026/)

### Inferences
- The lessons for hostd:
  - Keep stock compose files visible and runnable without hostd (low lock-in, as with Cosmos and CasaOS).
  - Get Umbrel-level polish from a small set of manifest fields: web port, generated credentials shown in the UI, a data root.
  - Ship HTTPS and an "Open" flow out of the box (CasaOS's biggest gap).
  - Pin versions and guard against breaking updates (HA's `breaking_versions`). Avoid Cosmos-style `:latest` with auto-update.
- Concrete addon.toml additions suggested by this survey:
  - `[web] port, path, auth=true|false`
  - `[[secrets]] name, length, show=true`
  - `[data] dir`, plus keep-on-uninstall
  - `[health] url` (http/tcp)
  - `startup = "services|application"`
  - `[options]` typed schema
  - `[[requires]]` other add-ons
  - `breaking_versions`
  - hooks limited to pre-start/post-install, and non-fatal (as in Umbrel)

### Gaps
- I did not mine Reddit r/selfhosted or XDA threads directly. The opinions above come from 2026 comparison blogs whose authors give their own evaluations; the cloudsat article states it contains no user reviews.
- I did not research Unraid Community Apps or Portainer/Dockge praise and complaints.
