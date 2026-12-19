# App folders

Each folder here is a service for `~/.config/containers/systemd/<name>/`:
Podman Quadlet files that systemd runs, and a `Caddyfile` that serves it over
HTTPS on its own port of `<machine>.local`. Copy a folder there; hostd lists it
within a second, creates the secrets it names, and reloads Caddy.

| Folder | What | HTTPS |
| --- | --- | --- |
| `jupyter` | JupyterLab with real-time collaboration, GPU | `https://core.local:8889` |

Before the first start: GPU containers get the card the way v1 gave it (the driver's
libraries, `nvidia-modprobe` for the uvm module, and the `/dev/nvidia*` devices; no
extra package). The volume `hostd-jupyter_work` is v1's: the notebooks carry over.
`jupyter` builds its image from `Containerfile` (`jupyter-build.build`).
