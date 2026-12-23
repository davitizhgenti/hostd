# hostd v2

hostd is glue. Desktop entries say what apps there are, Podman Quadlet files
say what services there are, systemd runs all of them, Caddy serves them over
HTTPS, and the TV shell shows them. hostd only connects these, and adds the two
rules nothing else has: a game is refused while a GPU job runs, and an app's
launcher is started before it. The plan and its reasons are in `plan.md`.

## Install

```sh
sudo apt install ./hostd_<version>_amd64.deb   # every root step, once
loginctl enable-linger "$USER"                 # the user's services run without a login
```

In `~/.config/sway/config`: `include /usr/share/hostd/sway.conf`. That imports
the session's variables into the user's systemd, starts the shell, binds Super
to the menu (up, or away if it is up), and makes every app fill the screen and
take the focus when it opens. The menu sits over every window, a game too;
choosing an app puts it away, so the app is in front. A controller works with no setup: its Guide button opens
and closes the menu, and while the menu is up the pad moves (A chooses, B goes
back, X or Start shows the options, LB/RB change category). Games keep the pad:
the shell never takes it from them. With neither at hand, a phone or a computer's
browser can be the TV's mouse, keyboard and remote: `apps/README.md`, "The remote". For live
television, `apps/tv` opens on a channel and needs only those keys: the same file, "TV".

## Keys in the menu

Arrows move, Enter opens, Esc goes back, **Tab** shows an app's options (so do the
Menu key and a right click), Del closes a running app, Super opens or puts away the
menu. Typing on Apps filters it. The bottom right always names the keys that apply.

The tabs are Apps, **Services** (what runs in the background), Settings and Status;
`~/.config/hostd/menu.toml` makes a folder of apps, such as Games, a tab of its own.

## The connection

By the clock the menu shows **Cable** or **Wi-Fi**, or in red **No internet** (connected,
but nothing answers) or **Not connected**. When the internet goes or comes back a notice
says so over whatever is on the screen. Status has the address and the Wi-Fi signal. To
know, hostd asks `network-test.debian.org` once a minute, the page NetworkManager asks.

A Debian installed over Wi-Fi does not use a cable plugged in later. Name its port once
(`ip -br link` lists it, here `eno1`), and give it an address that stays, for the remote;
the cable is then preferred, and Wi-Fi is the spare. Reserve that address in the router too.

```sh
printf 'allow-hotplug eno1\niface eno1 inet dhcp\n' | sudo tee /etc/network/interfaces.d/eno1
printf '\ninterface eno1\nstatic ip_address=192.168.1.29/24\nstatic routers=192.168.1.1\nstatic domain_name_servers=192.168.1.1\n' | sudo tee -a /etc/dhcpcd.conf
# Each port answers for its own address only: else Wi-Fi and the cable take each other's for a stranger's.
printf 'net.ipv4.conf.all.arp_ignore=1\nnet.ipv4.conf.all.arp_announce=2\n' | sudo tee /etc/sysctl.d/60-arp.conf
sudo reboot
```

## Screens

With a TV plugged in, the menu and every app are on the TV, and a laptop's own
panel (eDP, LVDS, DSI) shows a mirror of it; unplugged, the panel is the screen.
`kanshi` (with `/usr/share/hostd/kanshi.conf`, started by `sway.conf`) runs
`/usr/lib/hostd/screens` on each change, which starts or stops `wl-mirror`, keeps the pointer on the TV, and sends the sound to
it (back to the machine's own speakers when it goes). Both
are recommended packages: `sudo apt install kanshi wl-mirror`. A box with one
screen needs neither.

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
`<hostname>.local`. A ready-made folder for Jupyter is in
`apps/`.

hostd notices the folder within a second: systemd is reloaded, the secret
`jupyter-token` is created with a random value the first time the service
starts and shown in the service's options in the menu, and Caddy is reloaded
for the new site. Only secrets named in `X-Hostd-Secret` are made by hostd; others
(`Secret=` alone) you create: `printf VALUE | podman secret create NAME -`. Keys in `[Unit]`: `X-Hostd-Secret` (secrets to show),
`X-Hostd-Gpu`, `X-Hostd-Folder`, `X-Hostd-Icon` (an icon name, or an image file in the app's folder), `X-Hostd-Status` (a local
URL answering the menu's status-page JSON; its `image`, a `data:` URL, is drawn beside the lines), and for an app with a window on the
TV, `X-Hostd-Surface=window` and `X-Hostd-Window=` (its Wayland app ID or X11
class): it is listed with the apps, and opening it starts its container (see
`apps/chromium`). An unknown `X-Hostd-*` key is an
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
marked `X-Hostd-Gpu=none` is a resident engine (a service that keeps a model on
the card all the time): its processes are not jobs. Jupyter, marked `compute`, counts while a kernel
uses CUDA.
A container gets the card by mounting the driver's libraries and the
`/dev/nvidia*` devices (see `apps/jupyter/jupyter.container`: no extra package,
and symlinked libraries need no edit when the driver updates). A GTX 1050 Ti
(Pascal) stays on driver 580 and CUDA 12.x.

## Updates

`hostd-update.timer` (daily) installs the newest hostd release from GitHub,
restarts every user's hostd, and goes back to the version before if one does
not answer (docs/decisions/0013). To release: set the version in `Cargo.toml`,
commit, then tag it and push the tag:

```sh
git tag v2.0.0-alpha.2 && git push origin v2.0.0-alpha.2
```

CI builds the package and attaches it, with its `SHA256SUMS`, to the GitHub
release; every machine picks it up within a day. To update now:
`sudo systemctl start hostd-update.service` (`journalctl -u hostd-update` says
what it did).

## Develop

`make check` runs every gate CI runs; `make live` also runs the daemon against
your own user systemd; `make e2e` installs the package in a Debian 13 container
with systemd and checks it end to end. See `CLAUDE.md`.
