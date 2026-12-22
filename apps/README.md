# App folders

Each folder here is a service for `~/.config/containers/systemd/<name>/`:
Podman Quadlet files that systemd runs, and a `Caddyfile` that serves it over
HTTPS on its own port of `<machine>.local`. Copy a folder there; hostd lists it
within a second, creates the secrets it names, and reloads Caddy.

| Folder | What | HTTPS |
| --- | --- | --- |
| `jupyter` | JupyterLab with real-time collaboration, GPU | `https://core.local:8889` |
| `remote` | Any phone or computer as the TV's mouse, keyboard and remote (below) | `https://<address>:8893` |
| `chromium` | Chromium, a window on the TV (Debian's package in a container) | — |

Before the first start: GPU containers get the card the way v1 gave it (the driver's
libraries, `nvidia-modprobe` for the uvm module, and the `/dev/nvidia*` devices; no
extra package). The volume `hostd-jupyter_work` is v1's: the notebooks carry over.
`jupyter` builds its image from `Containerfile` (`jupyter-build.build`).

## The remote

```sh
cp -r /usr/share/hostd/apps/remote ~/.config/containers/systemd/ && hostctl open remote
```

On the TV, open Services, then Remote: scan the QR code with a phone, or open
the address on a computer and enter the code. That device is then known and
connects by itself; the page's "More" lists the known ones, each with Forget.

- **On a phone:** a touchpad (tap, two fingers to scroll or right-click, tap and
  hold to drag), the remote's buttons, and the phone's own keyboard in any language.
- **On a computer:** click, and its mouse and keyboard are the TV's; Esc gives
  them back. Over HTTPS in Chrome or Edge ("Use the full keyboard") that includes
  the Windows key, Alt+Tab and Esc, which is then held to leave. The browser
  warns once about the certificate, which is this machine's own. Firefox and
  Safari keep the Windows key for the computer: F2 opens the menu, F1 is Esc.

A connected device can do whatever a keyboard at the machine can, so connect
only your own. The page on port 8890 is plain HTTP: what is typed there crosses
the home network unencrypted (the HTTPS one does not have that problem).
