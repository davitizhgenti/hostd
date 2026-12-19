# App folders

Each folder here is a service for `~/.config/containers/systemd/<name>/`:
Podman Quadlet files that systemd runs, and a `Caddyfile` that serves it over
HTTPS on its own port of `<machine>.local`. Copy a folder there; hostd lists it
within a second, creates the secrets it names, and reloads Caddy.

| Folder | What | HTTPS |
| --- | --- | --- |
| `jupyter` | JupyterLab with real-time collaboration, GPU | `https://core.local:8889` |
| `opportunity` | Opportunities: page, worker (GPU), FlareSolverr, status for the menu | `https://core.local:8443` |

Before the first start:

- GPU containers get the card the way v1 gave it (the driver's libraries and the
  `/dev/nvidia*` devices, no extra package). The volumes are v1's
  (`hostd-opportunity_*`, `hostd-jupyter_work`): the data carries over.
- `jupyter` builds its image from `Containerfile` (`jupyter-build.build`).
- `opportunity` needs its images (`deploy/container/build.sh` in its own
  repository) and a contact address: `printf you@example.org | podman secret create opp-contact -`.
