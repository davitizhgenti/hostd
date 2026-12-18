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
for u in packaging/system/*; do install -D -m644 "$u" "$root/usr/lib/systemd/system/$(basename "$u")"; done
install -D -m644 packaging/50-hostd.conf "$root/usr/lib/sysctl.d/50-hostd.conf"
install -D -m644 README.md "$root/usr/share/doc/hostd/README.md"
# The update source, once there is a signing key (README: Updates).
if [ -f packaging/hostd-archive.asc ]; then
    install -D -m644 packaging/hostd-archive.asc "$root/usr/share/keyrings/hostd-archive.asc"
    install -D -m644 packaging/hostd.sources "$root/etc/apt/sources.list.d/hostd.sources"
fi
mkdir -p "$root/usr/share/hostd/shell"
(cd shell && find hostd-shell hostd_shell qml icons tokens.json tokens.toml -type f ! -path '*__pycache__*' \
    -exec install -D -m644 {} "$root/usr/share/hostd/shell/{}" \;)
chmod 755 "$root/usr/share/hostd/shell/hostd-shell"

mkdir -p "$root/DEBIAN"
[ ! -e "$root/etc/apt/sources.list.d/hostd.sources" ] || echo /etc/apt/sources.list.d/hostd.sources > "$root/DEBIAN/conffiles"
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
 qml6-module-org-kde-layershell, qt6-wayland, qt6-svg-plugins, fonts-inter
Recommends: input-remapper, nvidia-smi
Suggests: nvidia-container-toolkit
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
    # GPU containers (AddDevice=nvidia.com/gpu=all) need NVIDIA's CDI spec.
    if command -v nvidia-ctk >/dev/null; then nvidia-ctk cdi generate --quiet --output=/etc/cdi/nvidia.yaml || true; fi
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
fi
SCRIPT
chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm"

mkdir -p dist
out="dist/hostd_${version}_${arch}.deb"
dpkg-deb --root-owner-group --build "$root" "$out" >/dev/null
echo "$out"
