# Infrastructure primitives for hostd (rootless Podman, Quadlet, local HTTPS, secrets, privilege)

Version baseline (Debian 13 trixie): Podman **5.4.2** ([packages.debian.org](https://packages.debian.org/trixie/podman)), podman-compose **1.3.0** ([packages.debian.org](https://packages.debian.org/trixie/podman-compose)), systemd 257. The trixie podman package *Recommends* passt and slirp4netns and *Suggests* docker-compose, not podman-compose ([packages.debian.org](https://packages.debian.org/trixie/podman)). Note: the upstream GitHub repo now shows up as `podman-container-tools/podman`, not `containers/podman`. Old issue URLs redirect.

## 1. Rootless Podman networking at boot (pasta, rootless-netns, network-online)

### Takeaway
In rootless Podman 5.x, pasta copies the host's addresses and routes **once**, when it starts. For bridge networks, one shared "rootless-netns" (with one pasta process) lives until the last container using it stops. If that happens before the LAN is up, containers have no default route or DNS until every container on that netns stops. Podman 5.3+ Quadlet units wait for `podman-user-wait-network-online.service` automatically. Containers started by podman-compose (or by hostd directly) do **not** get that wait, so hostd has to order itself after it and/or detect a broken netns and rebuild it.

### Cited Findings
- With Podman 5, pasta became the default rootless network backend. After upgrading, rootless Quadlet containers failed at boot with "pasta failed with exit code 1: External interface not usable" but started fine by hand. Maintainer Luap99: "You cannot wait for system units from user units". User units cannot see the system `network-online.target`. — [podman #22197](https://github.com/podman-container-tools/podman/issues/22197)
- Passt maintainer sbrivio-rh: pasta looks for "an interface with a route", not necessarily a default route. — [podman #22197](https://github.com/podman-container-tools/podman/issues/22197)
- Podman docs: if pasta finds no interface with a default route, it picks an interface only if exactly one has a valid route. With no default route and several interfaces with routes, pasta fails to start. The fix is to pin the interface with pasta `-i`, or set defaults in containers.conf `[network] pasta_options`. — [podman-network docs via search summary](https://docs.podman.io/en/stable/markdown/podman-network.1.html)
- Podman 5.3.0 (rc2 onward), release note: "Quadlet user units now correctly wait for the network to be ready to use via a new service, podman-user-wait-network-online.service, instead of the user session's nonfunctional network-online.target." — [Podman v5.3.0 release](https://github.com/containers/podman/releases/tag/v5.3.0); [linuxiac](https://linuxiac.com/podman-5-3-promises-an-enhanced-rootless-networking/)
- That unit is `/usr/lib/systemd/user/podman-user-wait-network-online.service`, with `ExecStart=sh -c 'until systemctl is-active network-online.target; do sleep 0.5; done'`. The user generator adds the dependency automatically. — [eriksjolund/podman-networking-docs](https://github.com/eriksjolund/podman-networking-docs) (via search summary)
- podman-systemd.unit(5): for rootless units Quadlet adds `After=`/`Wants=` on `podman-user-wait-network-online.service`, and on `network-online.target` for root. To opt out, set `DefaultDependencies=false` in the `[Quadlet]` section (added in 5.3, useful for `Network=none`). — [podman-systemd.unit(5)](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
- Caveats of the workaround: it can delay boot by about 90 s if `network-online.target` never starts (tracked in #24796). On some systems pasta still failed after `network-online.target` went active. `podman-restart.service` and `podman-kube@.service` were not covered at first (#24637). — [podman #22197](https://github.com/podman-container-tools/podman/issues/22197)
- Issue #22637 (Fedora 40, Podman 5.0.2, Quadlets with Linger=yes, systemd-networkd): DNS and even `ping 9.9.9.9` failed inside containers after boot "until I remove /run/user/1000/containers/networks/rootless-netns/ and restart the service". The reporter's workaround was a user `network-online.service` that runs `systemd-networkd-wait-online`, with Quadlets set to `Wants=`/`After=` it. Closed as a duplicate of #22197. — [podman #22637](https://github.com/podman-container-tools/podman/issues/22637)
- A very recent report (lerd #2047, rootless podman with netavark + pasta; the issue cites podman 6.1.2): the shared rootless-netns pasta started before the real NIC had its default route and templated on `docker0`. The namespace had no default route, so the aardvark DNS at 169.254.1.1 was unreachable. To diagnose, run `podman unshare --rootless-netns ip route` and check `/run/user/1000/containers/networks/rootless-netns/info.json`. — [lerd #2047](https://github.com/lerd-env/lerd/issues/2047)
- Root cause (lerd PR #2054): NetworkManager reported "online" while the only interface with an address was the link-down `docker0` bridge. Pasta "never revisits" the namespace when the real NIC comes up. The fix: on start, check whether the netns lacks a default route while the host has one. If so, stop every container on that network so pasta exits, then start them again on a fresh netns. Report it if a foreign container still holds the netns, and add a "doctor" check. — [lerd PR #2054](https://github.com/lerd-env/lerd/pull/2054)
- Upstream passt still copies routes once, from the template interface, at startup (`nl_route_dup`). Host-side netlink monitoring ("late binding") was dropped from the 2026 "multiple addresses and late binding" series ("Skipped late binding commit for now", v6). — [passt-dev v6 cover letter](https://archives.passt.top/passt-dev/20260322004333.365713-1-jmaloy@redhat.com/); [patch 07/13 review](https://archives.passt.top/passt-dev/acIl9bTTD-GwU3OM@zatzit/)
- RHEL 9.5: rootless containers on hosts without a default route lose network access ("External interface not usable"). — [Red Hat solution 7097274](https://access.redhat.com/solutions/7097274)

### Inferences
- **The trap for hostd:** trixie ships Podman 5.4.2, so the wait unit exists. But it is only wired into **Quadlet-generated** units. A `hostd.service` (systemd --user) that runs `podman-compose up` gets no such ordering. Cheap fix: add `Wants=podman-user-wait-network-online.service` and `After=podman-user-wait-network-online.service` to hostd's user unit, or to whatever user unit starts the apps.
- `network-online.target` is only as good as the system's wait-online service (NetworkManager-wait-online or systemd-networkd-wait-online). A false "online" (only docker0, a link-local address, or Wi-Fi not yet associated) still breaks things. Since pasta never refreshes, hostd needs a **self-heal loop**: compare `podman unshare --rootless-netns ip route show default` with the host's `ip route show default`. If the netns has none and the host does, stop every container on bridge networks, then start them again. The same check makes a good "doctor" or status-strip item.
- Belt and braces: hostd could check for a host default route and a working resolver before starting any containers, and not trust `network-online.target` alone.
- Avoid Docker installed alongside Podman: docker0 confuses pasta's interface choice. Otherwise pin `pasta_options = ["-i", "<lan-if>"]` in `~/.config/containers/containers.conf`.
- slirp4netns is still available (`--network slirp4netns`, or `default_rootless_network_cmd` in containers.conf). It may be less affected by the "copy host routes at start" behavior because it uses its own fixed 10.0.2.0/24 NAT with a default route. This is unverified; see Gaps.

### Gaps
- No confirmation of whether slirp4netns-based rootless-netns avoids the stale-route problem. Podman 5 dropped slirp4netns for the shared rootless-netns (pasta only), but I did not verify this in a source.
- No upstream Podman fix found that makes rootless-netns pick up route changes after start, as of late 2026.
- Not checked: whether trixie's passt version handles "no default route, one interface with a route" differently from newer versions.

## 2. Quadlet vs podman-compose vs docker compose; health checks; auto-update; generating Quadlets

### Takeaway
Quadlet is the upstream-recommended, systemd-native path. Every container becomes a real user unit with boot ordering, a network-online dependency, `Notify=healthy`, and `AutoUpdate=`. podman-compose (1.3.0 in trixie) only gained `depends_on: condition: service_healthy` in 1.3.0, and it still has hang and error bugs. A daemon can generate Quadlet files itself (they are simple INI) or use podlet to convert compose files.

### Cited Findings
- Quadlet file types: `.container`, `.pod`, `.kube`, `.network`, `.volume`, `.build`, `.image`, `.artifact` (`.artifact` is experimental). Rootless search path: `~/.config/containers/systemd/` (`$XDG_CONFIG_HOME/containers/systemd/`). — [podman-systemd.unit(5)](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
- `HealthCmd=` maps to `--health-cmd` (`none` disables a healthcheck). `Notify=healthy` delays the systemd startup notification until Podman marks the container healthy, and needs a healthcheck. — [podman-systemd.unit(5)](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
- `AutoUpdate=registry` (needs a fully-qualified image reference) or `AutoUpdate=local`. `.kube` files take per-container `name/(local|registry)`. — [podman-systemd.unit(5)](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
- Podman 5.6.0 (Aug 2025) added `podman quadlet install|list|print|rm` to manage the current user's Quadlets. Not available in the remote client. — [Podman v5.6.0 release](https://github.com/containers/podman/releases/tag/v5.6.0); [podman-quadlet(1)](https://docs.podman.io/en/latest/markdown/podman-quadlet.1.html). **Not in trixie's 5.4.2.**
- 5.6.0 also added `Environment=` without a value (inherit from host), `.pod` `Label=`/`ExitPolicy=`, and `.network` `InterfaceName=`. — [v5.6.0 search summary](https://github.com/containers/podman/releases/tag/v5.6.0)
- **podlet** generates Quadlet files from `podman run`, `pod create`, `kube play`, `network create`, `volume create`, `build`, `image pull`, `artifact pull`, from compose files, or from existing objects (`podlet generate`). It can output a single `.quadlets` file for `podman quadlet install`, or kube YAML. Unsupported compose options are an error, not silently dropped. Compose interpolation is not supported. `--podman-version` covers 4.4 to 5.8. The project says to review the output before use. — [containers/podlet](https://github.com/containers/podlet)
- podman-compose before 1.3.0 ignored `depends_on` conditions and treated them all as `service_started`. — [podman-compose #866](https://github.com/containers/podman-compose/issues/866); [#575](https://github.com/containers/podman-compose/issues/575)
- 1.3.0 added conditional dependencies (PR #1082). Known bugs remain: `up` hangs forever enforcing `service_healthy` ([#1183](https://github.com/containers/podman-compose/issues/1183)), and `exec.fifo` errors with `service_healthy` that go away with `service_started` ([#1119](https://github.com/containers/podman-compose/issues/1119), Jan 2025). Healthchecks fail in images without `/bin/sh` ([#866 comment](https://github.com/containers/podman-compose/issues/866)). A single service cannot be recreated when a `service_healthy` dependent exists ([#1177](https://github.com/containers/podman-compose/issues/1177)).
- `podman compose` with the docker-compose backend avoids the #1119 bug but has no pod support. — [podman-compose #1119](https://github.com/containers/podman-compose/issues/1119)

### Inferences
- For hostd, "simple app spec → generated `.container` + `.network` + `.volume` files" is very achievable: hostd is in Go and the format is INI. hostd then calls `systemctl --user daemon-reload` and `start app-x.service`. That gives restart policies, journald logs, boot ordering (`After=` on other app units or `Requires=`), the network-online wait, `Notify=healthy` gating of dependents, and `podman auto-update` (via `podman-auto-update.timer`) for free. hostd would not need a long-running compose process.
- On trixie (5.4.2), hostd must write files into `~/.config/containers/systemd/` itself (no `podman quadlet install`). Generated keys must stay within what 5.4 supports; podlet's `--podman-version 5.4` helps.
- Pragmatic migration: keep compose files as the "app format" for upstream compatibility, convert them with podlet (or hostd's own converter) at install time, and reject unsupported keys with a clear message.
- If hostd stays on podman-compose, use short-form `depends_on` plus hostd-side readiness waits (`podman wait --condition healthy <ctr>`, or poll `podman healthcheck run`), rather than relying on `service_healthy`.

### Gaps
- Did not verify the exact Quadlet key additions per version between 5.0 and 5.4 (for example, when `HealthCmd`, `Notify=healthy`, and `.build` landed). The man page has no version tags.
- Did not specifically verify podman-compose's healthcheck `CMD` array handling bug. Only the `/bin/sh` dependency was found.

## 3. Automatic HTTPS on a LAN

### Takeaway
There are four options, in increasing order of browser-trust quality:
- **Caddy internal CA** (zero external dependency, but each client device must trust the root manually)
- **mDNS `.local`** (names only, no publicly trusted certs)
- **Tailscale HTTPS / Serve / Services** (publicly trusted `*.ts.net`, automatic, but only inside the tailnet, and names land in CT logs)
- **A real domain with DNS-01 wildcard** (publicly trusted on every device, but needs a domain, DNS API token, and a Caddy build with a DNS plugin)

Caddy runs fine rootless if the sysctl `net.ipv4.ip_unprivileged_port_start` is lowered once. hostd can drive it through the admin API on a Unix socket.

### Cited Findings
- Caddy local HTTPS: it creates its own CA (Smallstep libraries), with the root in `<data>/pki/authorities/local`. By default the root signs only intermediates. It serves IPs and internal hostnames with locally-trusted certs and uses no ACME/DNS. — [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https)
- Trust install: on first use Caddy tries to install the root into the system trust store and prompts for a password if it lacks permission. When unprivileged, run `caddy trust` as a privileged user (`caddy untrust` removes it). Automatic install "isn't guaranteed" in containers or unprivileged services. Disable with `skip_install_trust`. — [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https); [Caddyfile options](https://caddyserver.com/docs/caddyfile/options)
- `local_certs` global option: all certificates are issued internally by default. `pki { ca local { root_cn, intermediate_lifetime } }`: intermediate default 7d, root default 3600d. — [Caddyfile options](https://caddyserver.com/docs/caddyfile/options)
- On-demand TLS: certs are obtained at the first handshake and must be restricted with an `ask` endpoint (`?domain=`; a 2xx response allows it). Restrictions are global. — [Automatic HTTPS](https://caddyserver.com/docs/automatic-https); [options](https://caddyserver.com/docs/caddyfile/options)
- DNS-01 needs a DNS provider plugin, i.e. a custom Caddy build (`acme_dns cloudflare {env.CLOUDFLARE_API_TOKEN}`). It disables HTTP/TLS-ALPN challenges and supports CNAME delegation of `_acme-challenge`. Let's Encrypt wildcards require DNS-01. Since Caddy 2.10, subdomains in the config reuse a configured wildcard cert instead of getting individual certs. — [Automatic HTTPS](https://caddyserver.com/docs/automatic-https); [options](https://caddyserver.com/docs/caddyfile/options)
- Tailscale `.ts.net` certs through Caddy: Caddy must run as root, or tailscaled must grant its user permission. — [Automatic HTTPS](https://caddyserver.com/docs/automatic-https)
- Caddy admin API: default `localhost:2019`. `POST /load` swaps the config atomically and rolls back on failure. Use `PUT /config/...` to insert (array index) and `PATCH` to replace. Tag objects with `"@id"` and address them as `/id/<id>/...`. The config is autosaved after each change, and `caddy run --resume` restores the last working config. The docs recommend a permissioned Unix socket on shared hosts: `admin unix//run/caddy-admin.sock`. — [Caddy API](https://caddyserver.com/docs/api); [options](https://caddyserver.com/docs/caddyfile/options)
- Tailscale HTTPS: enable MagicDNS and HTTPS in the admin console. `tailscale cert` gets Let's Encrypt certs via a DNS-01 TXT record on `*.ts.net`, with the private key kept local. Names are `machine.tailnet-name.ts.net` and are published to Certificate Transparency ("Do not enable … if any of your machine names contain sensitive information"). Cert files from `tailscale cert` last 90 days and the user must renew them; the Caddy integration renews automatically. — [Tailscale: Enabling HTTPS](https://tailscale.com/kb/1153/enabling-https)
- Tailscale Serve: `tailscale serve 3000` proxies localhost to the tailnet over HTTPS and needs HTTPS certs enabled. Port proxying does not need root; serving files, dirs, or sockets does. It can inject identity headers (`Tailscale-User-Login`, …). — [Tailscale Serve](https://tailscale.com/kb/1312/serve)
- Tailscale Services (client ≥1.86): each app gets its own MagicDNS name and TailVIP (`svc:<name>` → `<name>.<tailnet>.ts.net`) via `tailscale serve --service=svc:web --https=443 127.0.0.1:8080`. The host must be **tagged**, not user-owned. Each service is defined in the admin console (or auto-approved). — [Tailscale Services docs](https://tailscale.com/docs/features/tailscale-services) (via search summary); [itsfoss](https://itsfoss.com/tailscale-services/)
- Rootless low ports: `net.ipv4.ip_unprivileged_port_start=443` (or `=80` for Caddy's HTTP redirect / HTTP-01) in `/etc/sysctl.d/*.conf` lets rootless Podman publish those ports. Publish `443/udp` too for HTTP/3. Inside the container, unprivileged users may also need `Sysctl=net.ipv4.ip_unprivileged_port_start=80`. Setcap is an alternative, but Red Hat notes it has limitations with podman. — [podman rootless.md](https://github.com/containers/podman/blob/main/rootless.md); [Red Hat 7044059](https://access.redhat.com/solutions/7044059); [oneuptime guide](https://oneuptime.com/blog/post/2026-03-18-configure-ip-unprivileged-port-start-rootless-podman/view)

### Inferences
- **Effort and trust UX:**
  - **Caddy internal CA:** zero setup on the server, but **every client device** (phones, TVs, other PCs) must import the root manually. Android/iOS make this awkward, and some Android apps ignore user CAs. Good as a default for "it's HTTPS", poor for "no warnings anywhere". hostd could serve the root cert at a plain-HTTP URL with a QR code.
  - **Real domain plus DNS-01 wildcard** (`*.home.example.com` → LAN IP, via public or split DNS): best UX (trusted everywhere, no client setup). It needs the user to own a domain and give an API token, plus a Caddy build with the DNS module (e.g. `xcaddy` or the download page). LAN IPs in public DNS can be blocked by router DNS-rebind protection; this is a known issue but I found no source for it.
  - **Tailscale Serve/Services:** trusted certs with almost no config, but only for tailnet devices, with CT-log name exposure, and Services need tagged nodes.
- Recommended layering for hostd: Caddy as the single rootless ingress (one-time sysctl to 80), driven over the admin Unix socket, with routes tagged `@id: app-<name>` so hostd can PUT or DELETE per app. Default to `tls internal` (or HTTP on `.local`), with an optional "bring your domain" flow (DNS-01 wildcard) and an optional Tailscale mode.
- Running `caddy trust` on the server itself helps only the server's own browser. That matters for the kiosk ("screen") use case but not for other devices.

### Gaps
- Default leaf lifetime of Caddy's internal issuer: commonly cited as 12h, but not confirmed on the pages fetched.
- mDNS `.local`: not researched with sources. Publicly-trusted CAs cannot issue for `.local` or other internal names (CA/B Forum baseline requirements), so `.local` only works with a private CA. Avahi can publish extra `.local` CNAME/A names per app (e.g. via `avahi-publish`), but this was not verified here.
- `TS_PERMIT_CERT_UID` (letting a non-root user fetch Tailscale certs) and `tailscale up --operator=<user>` (letting a non-root user run `tailscale serve`) were not confirmed in the fetched docs.

## 4. Secrets

### Takeaway
Podman secrets are convenient to inject (`/run/secrets/<name>` or env vars, `Secret=` in Quadlet) but are **not encrypted at rest**. systemd credentials offer encryption, but encrypted credentials for **user** services did not work in 256/257 (trixie). For hostd, the honest model is: generate random per-app secrets, store them in podman secrets (or a 0600 file), and protect them with file permissions and UID isolation.

### Cited Findings
- `podman secret create` drivers: `file` (default, "read-protected file"), `pass` (GPG), `shell` (custom store/lookup/list/delete scripts). `--env=true` reads the value from an environment variable. Mounted at `/run/secrets/<name>`, with `uid`/`gid`/`mode` options. — [podman-secret-create(1)](https://docs.podman.io/en/latest/markdown/podman-secret-create.1.html)
- The file driver is unencrypted: base64 in `~/.local/share/containers/storage/secrets/filedriver/secretsdata.json` (0600). — [podman-secret-create v4 docs](https://docs.podman.io/en/v4.0.0/markdown/podman-secret-create.1.html); [Go pkg docs](https://pkg.go.dev/go.podman.io/common/pkg/secrets); [hofstede.it blog](https://blog.hofstede.it/podman-in-production-quadlets-secrets-auto-updates-and-docker-compatibility/)
- A Podman maintainer: at container creation, secrets are copied in plaintext into container storage on persistent disk, "so no matter what driver you use it is not encrypted". — [podman #26488](https://github.com/podman-container-tools/podman/issues/26488)
- systemd credentials: `LoadCredential=`, `LoadCredentialEncrypted=`, `SetCredential=` (unit files are world-readable, so not for secrets), `ImportCredential=`, exposed via `$CREDENTIALS_DIRECTORY` (user services must use the variable, not `/run/credentials/...`). `systemd-creds encrypt` uses AES256-GCM with a TPM2 and/or `/var/lib/systemd/credential.secret`. — [systemd.io CREDENTIALS](https://systemd.io/CREDENTIALS/)
- `systemd-creds --user` / `--uid=` (systemd 256+) encrypts user-scoped credentials. — [systemd-creds(1)](https://man7.org/linux/man-pages/man1/systemd-creds.1.html); [ArchWiki](https://wiki.archlinux.org/title/Systemd-creds). But `LoadCredentialEncrypted=` in **user** services was reported missing in 256 and 257. The workaround is a templated system service with `User=`. — [systemd #35877](https://github.com/systemd/systemd/issues/35877); [#33318](https://github.com/systemd/systemd/issues/33318)

### Inferences
- hostd can generate per-app secrets (32 random bytes, base64) at install time, for example for DB passwords or admin tokens. It stores them with `podman secret create --replace` (or `printf | podman secret create name -`) and references them as `Secret=app-db-pw,type=env,target=POSTGRES_PASSWORD` in generated Quadlets. That Quadlet syntax mirrors podman-run `--secret ...,type=env,target=`, which I did not verify in the fetched page.
- Surfacing to the user: show "reveal and copy" in hostd's UI behind local auth (`podman secret inspect --showsecret` exists in Podman 5; unverified here). Many apps need only the initial admin password shown once.
- Unencrypted-at-rest is acceptable for a single-user home box. Plain env files and compose files are no worse. Full-disk encryption is the real at-rest control.
- Unencrypted plain `LoadCredential=` from a 0600 file works in user units today. It is useful for hostd's own secrets (e.g. a DNS API token for Caddy).

### Gaps
- Did not confirm which systemd release (258+?) enabled encrypted credentials in the user manager.
- Did not verify `podman secret inspect --showsecret` or the Quadlet `Secret=` syntax in the man page text.

## 5. Privilege model: a minimal one-time root step

### Takeaway
Everything day-to-day (Quadlets or compose in `~/.config`, user units, Caddy routes via the admin API, Flatpak `--user`, podman secrets) can run as the service user with no sudo. The root step can shrink to one idempotent install action, ideally a `.deb` postinst or a single setup script, that sets a handful of system-level knobs.

### Cited Findings
- Rootless containers need subuid/subgid ranges and `uidmap`. The trixie podman package recommends `uidmap`, `passt`, `slirp4netns`, and `dbus-user-session`. — [packages.debian.org podman](https://packages.debian.org/trixie/podman)
- Binding 80/443 rootless needs a persistent `/etc/sysctl.d/` drop-in for `net.ipv4.ip_unprivileged_port_start`. — [podman rootless.md](https://github.com/containers/podman/blob/main/rootless.md); [oneuptime guide](https://oneuptime.com/blog/post/2026-03-18-configure-ip-unprivileged-port-start-rootless-podman/view)
- Rootless Quadlet users who need containers at boot without a login run with `Linger=yes` (loginctl enable-linger). — [podman #22637](https://github.com/podman-container-tools/podman/issues/22637)
- Encrypted systemd credentials for per-user workloads currently need a system unit templated with `User=`. — [systemd #35877](https://github.com/systemd/systemd/issues/35877)
- Caddy's CA root install into the system trust store needs privilege (`caddy trust` as root). — [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https)

### Inferences
- **One-time root step (postinst or `hostd setup` run once with sudo):**
  1. Create the service user (`sysusers.d` snippet or `adduser`) and give it `/etc/subuid` and `/etc/subgid` ranges.
  2. Run `loginctl enable-linger <user>` (or write `/var/lib/systemd/linger/<user>`).
  3. Write `/etc/sysctl.d/50-hostd.conf` with `net.ipv4.ip_unprivileged_port_start=80`.
  4. Install packages: podman, passt, uidmap, dbus-user-session, caddy, flatpak.
  5. Optionally run `caddy trust` (or copy the root into `/usr/local/share/ca-certificates` and run `update-ca-certificates`) for the kiosk browser.
  6. Optionally add a small polkit rule for the few privileged actions the UI exposes (reboot/suspend via logind, NetworkManager changes for the user), scoped to the hostd user's group.
- Anything that must stay privileged (e.g. a GPU or device udev rule, or a sleep/suspend inhibitor) should go into a tiny system unit or udev rule shipped by the package, not into runtime sudo calls. A narrow root helper (a socket-activated system service with a fixed set of verbs, authorized by polkit or SO_PEERCRED UID check) is cleaner than sudoers entries.
- systemd `DynamicUser=` is a poor fit for rootless Podman: the user has no stable subuid range and no persistent home for container storage. Use a static system user created by sysusers.d instead. This was not verified with a source.

### Gaps
- No primary sources gathered for polkit rule syntax, sysusers.d/tmpfiles.d semantics, or Debian postinst conventions. These are standard (see polkit(8), sysusers.d(5), tmpfiles.d(5), Debian Policy ch. 6) but were not fetched in this session.
- Not verified: whether `loginctl enable-linger` by the user themselves (without root) is allowed by default polkit policy on Debian 13.
