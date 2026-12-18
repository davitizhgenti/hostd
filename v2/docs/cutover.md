# Moving core from v1 to v2 (M5)

Every step below is checked by `make e2e` on a clean Debian 13; what is left is
what only you can do: root on core, the signing key, NVIDIA's repository.
A fresh install of core is fine (decided 2026-12-18); this keeps Debian and
replaces hostd.

## Once, on your laptop

1. The release key (README: Updates): create it, commit
   `v2/packaging/hostd-archive.asc`, add the secret `APT_SIGNING_KEY`.
2. Tag the release: `git tag v2.0.0-alpha.1 && git push --tags`. CI builds the
   package, signs the `apt` branch, and attaches the .deb to the release.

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
# NVIDIA's container toolkit (CDI for GPU containers), from NVIDIA's apt repository:
# https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html
sudo apt install nvidia-container-toolkit

# Every root step of v2, then the user's services without a login.
sudo apt install ./hostd_2.0.0~alpha.1_amd64.deb
sudo loginctl enable-linger serve
```

## As serve

```sh
# The session: hostd's part of sway.
echo 'include /usr/share/hostd/sway.conf' >> ~/.config/sway/config

# The services, from v2/apps (copy the folders), and their one hand-set secret.
cp -r apps/jupyter apps/opportunity ~/.config/containers/systemd/
printf you@example.org | podman secret create opp-contact -
# Opportunities' images come from its own repository: deploy/container/build.sh

# The controller: input-remapper, Guide → Super, pad → arrows, A → Enter, B → Escape.
```

Then reboot three times. After each: `hostctl ps` lists Steam's and the
services' state, `hostctl problems` is `[]`, `https://core.local:8889` and
`https://core.local:8443` answer (trust Caddy's root once per device:
`~/.local/share/caddy/pki/authorities/local/root.crt`), a game refuses to start
while a CUDA job runs, and the menu shows Jupyter's token in its options.

## After it holds

Delete v1 from the repository (everything outside `v2/` except `.github/` and
`plan-v2.md`), and move `v2/` to the root.
