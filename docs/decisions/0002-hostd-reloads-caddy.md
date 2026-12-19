# 0002: hostd reloads Caddy, not a .path unit

**Context.** The plan had a systemd `.path` unit reload Caddy when an app's
`Caddyfile` changes. Path units do not watch subdirectories, and each app is a
subdirectory of `~/.config/containers/systemd/`.

**Decision.** hostd already notices every change there (it reloads systemd
for Quadlet files). It keeps the apps' Caddyfiles in its catalog and asks
systemd to reload `hostd-caddy.service` when they change (`ExecReload` runs
`caddy reload`).

**Cost.** None in code size (a few lines); Caddy reloads only while hostd runs.
