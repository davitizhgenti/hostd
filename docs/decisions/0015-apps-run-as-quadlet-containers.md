# 0015: Apps run as Quadlet containers, as services do

**Context.** Apps came three ways: desktop entries of Debian packages, Flatpaks,
and Quadlet containers for services. Each needed its own handling, and a
Flatpak left hostd's unit for a scope of its own, so hostd lost track of it.
The owner wants one way of running apps and services, as simple as possible.

**Decision.** Every app, window or not, is a Podman Quadlet `.container` in an
app folder (`apps/<name>/`, copied to `~/.config/containers/systemd/`). A window
app says so in `[Unit]`: `X-Hostd-Surface=window`, and `X-Hostd-Window=` names
its window (app ID or class; the file's name if not given). hostd starts and
stops its Quadlet unit; Podman keeps the container inside that unit, so its
state is the unit's. The container gets the session's display and sound
sockets (`%t`, read-only), the GPU (`/dev/dri`), and a volume for its data.
Chromium is the first (`apps/chromium`); Steam follows once it is shown to
work in a container. Desktop entries and Flatpaks are still read meanwhile,
and go once their apps have moved.

**Cost.** An image per app, built on the machine the first time it starts.
A browser or game in a container needs the right sockets and devices passed
in, file by file, where a package just has them.
