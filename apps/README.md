# App folders

Each folder here is a service for `~/.config/containers/systemd/<name>/`:
Podman Quadlet files that systemd runs, and a `Caddyfile` that serves it over
HTTPS on its own port of `<machine>.local`. Copy a folder there; hostd lists it
within a second, creates the secrets it names, and reloads Caddy.

| Folder | What | HTTPS |
| --- | --- | --- |
| `jupyter` | JupyterLab with real-time collaboration, GPU | `https://core.local:8889` |
| `remote` | Any phone or computer as the TV's mouse, keyboard and remote (below) | `https://<address>:8893` |
| `tv` | Live channels, driven like a television (below) | — |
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
  hold to drag) or, with "123", a number pad; the remote's buttons, and the phone's own keyboard in any language.
- **On a computer:** click, and its mouse and keyboard are the TV's; Esc gives
  them back. Over HTTPS in Chrome or Edge ("Use the full keyboard") that includes
  the Windows key, Alt+Tab and Esc, which is then held to leave. The browser
  warns once about the certificate, which is this machine's own. Firefox and
  Safari keep the Windows key for the computer: F2 opens the menu, F1 is Esc.

A connected device can do whatever a keyboard at the machine can, so connect
only your own. The page on port 8890 is plain HTTP: what is typed there crosses
the home network unencrypted (the HTTPS one does not have that problem).

## TV

```sh
cp -r /usr/share/hostd/apps/tv ~/.config/containers/systemd/ && hostctl open tv
```

The first start builds its image, which takes a few minutes. After that it opens
on the channel you left. A remote's keys are enough: no mouse is needed or shown.

| Key | Does |
| --- | --- |
| Up, Down (Ch +, Ch −) | The next channel, the one before |
| 0 to 9 | A channel's number; OK goes there at once |
| OK | The list of channels; again: watch the lit one |
| Back | Closes the list; else the channel you came from |
| Options | What is on: number, name, quality, time |

Channels 1 to 10 are Georgian, from 20 on international. Each is the station's own
free stream, except Rustavi 2 and TV Pirveli: these play in Silk Go's own page,
which takes 3 to 5 seconds and comes to the screen once it plays. Its cookie
notice stays unanswered behind the picture. uBlock Origin Lite and a rule of the
app's own block advertisements there, and nothing but the video is drawn; not blocked are those within a broadcast. Mtavari closed in May 2025.

**Your own list:** put a `channels.toml` in the volume `hostd-tv_data`; it is read
instead of the shipped one (`apps/tv/channels.toml` shows the form). A line
`playlist = "https://…"`, or a file's name there, adds an M3U playlist, such as a
subscription's.
