# 0003: The package is built with dpkg-deb, and uses Debian's Caddy

**Context.** The plan named nfpm and Caddy's official static binary.

**Decision.** `packaging/build-deb.sh` builds the .deb with `dpkg-deb`, which
every Debian machine has: no extra tool. The package depends on Debian's
`caddy` (2.6 in trixie): everything hostd's Caddyfile uses (`tls internal`,
`local_certs`, glob `import`, an admin socket, `basic_auth`) is in 2.6. The
postinst disables Debian's system-wide `caddy.service`; hostd's runs per user.

**Cost.** Newer Caddy features (2.10's wildcard reuse) wait for Debian; if one
is needed, the dependency changes to the static binary in this script.
