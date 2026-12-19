# hostd v2

hostd is glue. Desktop entries say what apps there are, Podman Quadlet files
say what services there are, systemd runs all of them, Caddy serves them over
HTTPS, and the TV shell shows them. hostd only connects these, and adds the two
rules nothing else has: a game is refused while a GPU job runs, and an app's
launcher is started before it. The plan and its reasons are in `../plan-v2.md`.

## Install

```sh
sudo apt install ./hostd_<version>_amd64.deb   # every root step, once
loginctl enable-linger "$USER"                 # the user's services run without a login
```

In `~/.config/sway/config`: `include /usr/share/hostd/sway.conf`. That imports
the session's variables into the user's systemd, starts the shell, and binds
Super to the menu. To use a controller in the menu, map its Guide button to
Super and its pad to the arrow keys and Enter/Escape in input-remapper.

## Apps

A **window app** is any desktop entry (`~/.local/share/applications`,
Flatpak's exports, `/usr/share/applications`). Games a launcher writes in its
Flatpak sandbox (Steam's) are found too, listed under the launcher, and start
it first. Optional keys in `[Desktop Entry]`:

| Key | Meaning |
| --- | --- |
| `X-Hostd-Gpu=game` | Refused while a GPU job runs (default for `Categories=Game`); `none` turns that off |
| `X-Hostd-Folder=Games/Emulators` | Where the menu lists it |
| `X-Hostd-Stop=command` | Asks the app to quit before systemd stops it |

A **service** is a Podman Quadlet folder in `~/.config/containers/systemd/<name>/`:

```ini
# ~/.config/containers/systemd/jupyter/jupyter.container
[Unit]
Description=Jupyter
X-Hostd-Secret=jupyter-token
X-Hostd-Gpu=compute

[Container]
Image=quay.io/jupyter/scipy-notebook:latest
PublishPort=127.0.0.1:8888:8888
Secret=jupyter-token,type=env,target=JUPYTER_TOKEN
Volume=jupyter-work:/home/jovyan/work
HealthCmd=python3 -c 'import urllib.request as u; u.urlopen("http://127.0.0.1:8888/api", timeout=4)'
Notify=healthy

[Service]
ExecStartPre=-/usr/lib/hostd/netns-check
Restart=always

[Install]
WantedBy=default.target
```

```
# ~/.config/containers/systemd/jupyter/Caddyfile: https://core.local:8889
https://{$HOSTD_NAME}:8889 {
	tls internal
	reverse_proxy 127.0.0.1:8888
}
```

Each web app gets its own port of `<machine>.local` (mDNS, so every device
on the LAN finds it with no DNS server). `{$HOSTD_NAME}` is the machine's
`<hostname>.local`. Ready-made folders for Jupyter and Opportunities are in
`apps/`.

hostd notices the folder within a second: systemd is reloaded, the secret
`jupyter-token` is created with a random value the first time the service
starts and shown in the service's options in the menu, and Caddy is reloaded
for the new site. Only secrets named in `X-Hostd-Secret` are made by hostd; others
(`Secret=` alone) you create: `printf VALUE | podman secret create NAME -`. Keys in `[Unit]`: `X-Hostd-Secret` (secrets to show),
`X-Hostd-Gpu`, `X-Hostd-Folder`, `X-Hostd-Icon`, and `X-Hostd-Status` (a local
URL answering the menu's status-page JSON). An unknown `X-Hostd-*` key is an
error: `hostctl problems` lists every file that could not be used, and why.

Trust Caddy's root certificate once on each device:
`~/.local/share/caddy/pki/authorities/local/root.crt`.

## hostctl

```sh
hostctl apps | ps | problems
hostctl open ID | close ID | restart ID
hostctl action audio.volume.set percent=+5
ssh core hostctl ps          # from the laptop: SSH is the authentication
```

For the phone, `~/.config/hostd/Caddyfile` puts the API behind a password:

```
https://{$HOSTD_NAME} {
	tls internal
	basic_auth { me <hash from: caddy hash-password> }
	reverse_proxy unix/{$XDG_RUNTIME_DIR}/hostd.sock
}
```

## Scenes and rules

A scene is a script: `~/.config/hostd/scenes/movie` with `hostctl action audio.volume.set percent=40`
and `hostctl open org.videolan.VLC`. A rule is a systemd unit with a trigger: a
`.timer` (at a time), a `.path` (a file appears) or a udev rule (a device is
plugged in) that starts a service running `hostctl` or a scene.

## GPU

Everything runs on the NVIDIA card, and jobs win: a game (`X-Hostd-Gpu=game`)
is refused while a CUDA process runs on the card (`nvidia-smi pmon` type `C`; the
compositor and games are graphics, `G` or `C+G`), and the menu says which. A service
marked `X-Hostd-Gpu=none` is a resident engine (Opportunities' worker keeps its model on
the card): its processes are not jobs. Jupyter, marked `compute`, counts while a kernel
uses CUDA.
A container gets the card by mounting the driver's libraries and the
`/dev/nvidia*` devices (see `apps/jupyter/jupyter.container`: no extra package,
and symlinked libraries need no edit when the driver updates). A GTX 1050 Ti
(Pascal) stays on driver 580 and CUDA 12.x.

## Updates

`hostd-update.timer` (daily) installs a newer hostd from the `apt` branch of
the repository, restarts every user's hostd, and goes back to the version
before if one does not answer. It is off until there is a signing key, once:

```sh
gpg --quick-gen-key "hostd release" ed25519 sign never
gpg --armor --export "hostd release" > v2/packaging/hostd-archive.asc     # commit this
gpg --armor --export-secret-keys "hostd release"   # → the GitHub secret APT_SIGNING_KEY
```

From then on a tag `v<version>` (matching `Cargo.toml`) releases: CI builds the
package, signs the repository, and every machine picks it up within a day.

## Develop

`make check` runs every gate CI runs; `make live` also runs the daemon against
your own user systemd; `make e2e` installs the package in a Debian 13 container
with systemd and checks it end to end. See `CLAUDE.md`.
