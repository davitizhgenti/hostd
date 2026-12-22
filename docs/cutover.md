# Moving core from v1 to v2 (M5)

Every step below is checked by `make e2e` on a clean Debian 13; what is left is
what only you can do: root on core, the signing key, NVIDIA's repository.
A fresh install of core is fine (decided 2026-12-18); this keeps Debian and
replaces hostd.

## Once, on your laptop

1. Tag the release (README: Updates): CI attaches the .deb and its
   `SHA256SUMS` to the GitHub release, where every machine's daily update finds it.

## On core, as serve: v1 out

v1 put its units in `~/.config/systemd/user/`, where they would hide v2's
(same names), and its binaries in `~/.local/bin`. Flatpaks (Steam, Dolphin,
Chromium) and their data stay.

```sh
systemctl --user disable --now hostd.service hostd-shell.service hostd-update.timer hostd-rollback.service \
    hostd-steam-games.path hostd-steam-games.timer hostd-dolphin-games.path hostd-dolphin-games.timer 2>/dev/null
rm -f ~/.config/systemd/user/hostd*.service ~/.config/systemd/user/hostd*.timer ~/.config/systemd/user/hostd*.path
rm -f ~/.local/bin/hostd ~/.local/bin/hostctl ~/.local/bin/hostd-setup
systemctl --user daemon-reload
podman rm -af    # v1's compose containers; their volumes stay until you remove them
```

## On core, as an admin with sudo: v2 in

```sh
# Every root step of v2, then the user's services without a login.
sudo apt install ./hostd_2.0.0~alpha.1_amd64.deb
sudo loginctl enable-linger serve
```

## As serve

```sh
# The session: hostd's part of sway.
echo 'include /usr/share/hostd/sway.conf' >> ~/.config/sway/config

# The services, from apps/ (copy the folders), and their one hand-set secret.
cp -r apps/jupyter ~/.config/containers/systemd/

# The controller needs nothing: Guide opens the menu (docs/decisions/0012).
```

Then reboot three times. After each: `hostctl ps` lists Steam's and the
services' state, `hostctl problems` is `[]`, `https://core.local:8889` answers (trust Caddy's root once per device:
`~/.local/share/caddy/pki/authorities/local/root.crt`), a game refuses to start
while a CUDA job runs, and the menu shows Jupyter's token in its options.
