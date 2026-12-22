#!/bin/sh
# Builds dist/hostd_<version>_<arch>.deb from a release build: the binaries,
# the shell, the user units and the files the plan names. Every root step of
# a machine's setup is in this package; nothing else needs root.
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1 | tr - '~')
arch=$(dpkg --print-architecture)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT

"${CARGO:-cargo}" build --release --locked --quiet
install -D -m755 target/release/hostd "$root/usr/bin/hostd"
install -D -m755 target/release/hostctl "$root/usr/bin/hostctl"
for u in packaging/units/*.service; do install -D -m644 "$u" "$root/usr/lib/systemd/user/$(basename "$u")"; done
install -D -m644 packaging/applications/com.valvesoftware.Steam.desktop "$root/usr/share/hostd/applications/com.valvesoftware.Steam.desktop"
install -D -m644 packaging/caddy/Caddyfile "$root/usr/share/hostd/Caddyfile"
install -D -m644 packaging/sway.conf "$root/usr/share/hostd/sway.conf"
install -D -m755 packaging/netns-check "$root/usr/lib/hostd/netns-check"
install -D -m755 packaging/update "$root/usr/lib/hostd/update"
install -D -m755 packaging/screens "$root/usr/lib/hostd/screens"
install -D -m644 packaging/70-hostd-uinput.rules "$root/usr/lib/udev/rules.d/70-hostd-uinput.rules"
install -D -m644 packaging/71-hostd-wifi.rules "$root/usr/lib/udev/rules.d/71-hostd-wifi.rules"
mkdir -p "$root/usr/lib/modules-load.d" && echo uinput > "$root/usr/lib/modules-load.d/hostd.conf" && chmod 644 "$root/usr/lib/modules-load.d/hostd.conf"
# The optional app folders, ready to copy (apps/README.md).
(cd apps && find . -type f ! -path '*/tests/*' ! -path '*__pycache__*' -exec install -D -m644 {} "$root/usr/share/hostd/apps/{}" \;)
install -D -m644 packaging/kanshi.conf "$root/usr/share/hostd/kanshi.conf"
for u in packaging/system/*; do install -D -m644 "$u" "$root/usr/lib/systemd/system/$(basename "$u")"; done
install -D -m644 packaging/50-hostd.conf "$root/usr/lib/sysctl.d/50-hostd.conf"
install -D -m644 README.md "$root/usr/share/doc/hostd/README.md"
mkdir -p "$root/usr/share/hostd/shell"
(cd shell && find hostd-shell hostd_shell qml icons tokens.json tokens.toml -type f ! -path '*__pycache__*' \
    -exec install -D -m644 {} "$root/usr/share/hostd/shell/{}" \;)
chmod 755 "$root/usr/share/hostd/shell/hostd-shell"

mkdir -p "$root/DEBIAN"
cat > "$root/DEBIAN/control" <<CONTROL
Package: hostd
Version: $version
Architecture: $arch
Maintainer: Davit Zhgenti
Section: admin
Priority: optional
Depends: systemd, dbus-user-session, podman (>= 5.0), caddy, iproute2, wireplumber, pipewire-bin, sway, flatpak,
 python3, python3-gi, gir1.2-glib-2.0, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtqml,
 python3-pyside6.qtquick, python3-pyside6.qtnetwork, qml6-module-qtquick, qml6-module-qtquick-window,
 qml6-module-org-kde-layershell, qt6-wayland, qt6-svg-plugins, fonts-inter, python3-evdev, iw
Recommends: nvidia-smi, kanshi, wl-mirror
Description: glue between desktop apps, Podman Quadlet services, systemd and a TV menu
 hostd lists desktop entries and Quadlet containers, starts them as systemd
 units, refuses games while a GPU job runs, and serves the TV shell.
CONTROL
cat > "$root/DEBIAN/postinst" <<'SCRIPT'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    sysctl -q --load /usr/lib/sysctl.d/50-hostd.conf || true
    systemctl --global enable hostd.service hostd-caddy.service >/dev/null
    systemctl enable hostd-update.timer >/dev/null 2>&1 || true
    if [ -d /run/systemd/system ]; then systemctl start hostd-update.timer || true; fi
    # The remote's input device: now, without a reboot.
    if [ -d /run/systemd/system ]; then
        modprobe uinput 2>/dev/null || true
        udevadm control --reload 2>/dev/null && udevadm trigger --sysname-match=uinput 2>/dev/null || true
        # And Wi-Fi that does not nap (71-hostd-wifi.rules).
        for w in /sys/class/net/*/phy80211; do
            [ ! -e "$w" ] || iw dev "$(basename "$(dirname "$w")")" set power_save off || true
        done
    fi
    # Podman's user containers wait for the system's network-online.target
    # (podman-user-wait-network-online): the system must reach it at boot, or
    # every app and service in a container waits for it forever.
    systemctl add-wants multi-user.target network-online.target >/dev/null 2>&1 || true
    # The system Caddy of Debian's package is not used: hostd's runs per user.
    if [ -d /run/systemd/system ]; then systemctl disable --now caddy.service >/dev/null 2>&1 || true; fi
fi
SCRIPT
cat > "$root/DEBIAN/prerm" <<'SCRIPT'
#!/bin/sh
set -e
if [ "$1" = remove ]; then
    systemctl --global disable hostd.service hostd-caddy.service >/dev/null || true
    systemctl disable --now hostd-update.timer >/dev/null 2>&1 || true
    rm -f /etc/systemd/system/multi-user.target.wants/network-online.target
fi
SCRIPT
chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm"

mkdir -p dist
out="dist/hostd_${version}_${arch}.deb"
dpkg-deb --root-owner-group --build "$root" "$out" >/dev/null
echo "$out"
