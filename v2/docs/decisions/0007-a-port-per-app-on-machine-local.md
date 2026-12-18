# 0007: Each web app on its own port of <machine>.local, not a subdomain

**Context.** The plan's flows used names like `jupyter.core.lan`. Nothing on
the home network resolves those: there is no local DNS server, and adding one
is more to run than the problem is worth.

**Decision.** Every device already finds `core.local` through mDNS (avahi).
Each app's `Caddyfile` serves `https://{$HOSTD_NAME}:PORT` (`hostd-caddy.service`
sets `HOSTD_NAME=%H.local`): Jupyter on 8889, Opportunities on 8443, hostd's API
on 443. One trusted root covers them all.

**Cost.** Ports to remember instead of names; a bookmark per app.
