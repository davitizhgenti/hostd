#!/bin/sh
# The package end to end on a clean Debian 13 booted with systemd (a container
# standing in for a fresh machine): it installs with its real dependencies,
# hostd comes up for a user with linger, an app starts and stops through it,
# everything is back after a reboot, and removing the package disables it.
set -eu
podman=${1:-podman}
cd "$(dirname "$0")/.."
deb=$(ls dist/hostd_*.deb | tail -1)
name=hostd-e2e
$podman build -q -t hostd-e2e -f tests/e2e.Containerfile tests >/dev/null
$podman rm -f "$name" >/dev/null 2>&1 || true
$podman run -d --name "$name" --systemd=always -v "$PWD:/src:ro" hostd-e2e >/dev/null
trap '$podman rm -f "$name" >/dev/null 2>&1' EXIT
run() { $podman exec "$name" sh -c "$1"; }
as_screen() { run "runuser -u screen -- env XDG_RUNTIME_DIR=/run/user/\$(id -u screen) sh -c '$1'"; }
step() { echo "e2e: $*"; }
fail() { echo "e2e: FAILED: $*" >&2; run "journalctl --no-pager -n 40" >&2 || true; exit 1; }
wait_for() { for _ in $(seq 1 60); do if eval "$1" >/dev/null 2>&1; then return 0; fi; sleep 1; done; return 1; }

wait_for "run 'systemctl is-system-running --wait'" || true
step "install $(basename "$deb") with its dependencies"
run "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -q /src/$deb >/tmp/apt.log 2>&1" \
    || { run "tail -30 /tmp/apt.log"; fail "apt could not install the package"; }

step "the system reaches network-online.target at boot: Podman's user containers wait for it"
run "systemctl show -p Wants --value multi-user.target" | grep -qw network-online.target \
    || fail "nothing makes the system reach network-online.target: every container would wait for it forever"

step "the remote: its udev rule, its kernel module, its folder ready to copy"
run "grep -q uaccess /usr/lib/udev/rules.d/70-hostd-uinput.rules && grep -qx uinput /usr/lib/modules-load.d/hostd.conf \
    && test -f /usr/share/hostd/apps/remote/remote.container && test ! -e /usr/share/hostd/apps/remote/tests" || fail "the remote's files"
run "grep -q 'power_save off' /usr/lib/udev/rules.d/71-hostd-wifi.rules && command -v iw >/dev/null" || fail "Wi-Fi power saving is left on"

step "the user's hostd starts at boot (linger)"
run "loginctl enable-linger screen"
wait_for "as_screen 'systemctl --user is-active hostd.service'" || fail "hostd.service is not active"
wait_for "as_screen 'test -S \$XDG_RUNTIME_DIR/hostd.sock'" || fail "no API socket"

step "an app is listed, started and stopped through hostd"
as_screen 'mkdir -p ~/.local/share/applications && printf "[Desktop Entry]\nName=E2E\nExec=sleep 300\n" > ~/.local/share/applications/e2e.desktop'
wait_for "as_screen 'hostctl apps | grep -q \"^e2e \"'" || fail "the new desktop entry is not listed"
as_screen 'hostctl open e2e' >/dev/null || fail "open"
wait_for "as_screen 'systemctl --user is-active hostd-e2e.service'" || fail "the app's unit is not active"
as_screen 'hostctl ps' | grep -q 'running' || fail "ps does not show it"
as_screen 'hostctl close e2e' >/dev/null || fail "close"

step "a Quadlet file becomes a service hostd lists"
as_screen 'mkdir -p ~/.config/containers/systemd/web && printf "[Unit]\nDescription=Web\nX-Hostd-Secret=web-token\n[Container]\nImage=docker.io/library/busybox\n" > ~/.config/containers/systemd/web/web.container'
wait_for "as_screen 'hostctl apps | grep -q \"^web .*background\"'" || fail "the Quadlet service is not listed"
as_screen 'systemctl --user cat web.service' >/dev/null || fail "systemd was not reloaded: no web.service"
as_screen 'hostctl problems' | grep -q '^\[\]' || fail "problems listed: $(as_screen 'hostctl problems')"

step "the shipped app folders: Quadlet reads them, health checks are valid sh, hostd lists them, Caddy accepts their sites"
run "python3 /src/scripts/check-apps.py /src/apps" || fail "check-apps"
as_screen 'cp -r /src/apps/jupyter ~/.config/containers/systemd/'
wait_for "as_screen 'hostctl apps | grep -q \"^jupyter .*compute\"'" || fail "the app folders are not listed"
as_screen 'hostctl problems' | grep -q '^\[\]' || fail "problems listed: $(as_screen 'hostctl problems')"
as_screen 'systemctl --user cat jupyter.service jupyter-build-build.service' >/dev/null || fail "no units generated for the app folders"
as_screen 'HOSTD_NAME=core.local caddy validate --config /usr/share/hostd/Caddyfile --adapter caddyfile' >/dev/null 2>&1 \
    || { as_screen 'HOSTD_NAME=core.local caddy validate --config /usr/share/hostd/Caddyfile --adapter caddyfile' >&2; fail "Caddy refuses the sites"; }
wait_for "as_screen 'systemctl --user is-active hostd-caddy.service'" || fail "hostd-caddy.service is not active"

step "an update installs from the newest GitHub release, and a broken one rolls back by itself"
installed=$(run "dpkg-query -W -f='\${Version}' hostd")
run "mkdir -p /etc/systemd/system/hostd-update.service.d && printf '[Service]\nEnvironment=HOSTD_RELEASES=http://127.0.0.1:8099/releases\n' > /etc/systemd/system/hostd-update.service.d/e2e.conf && systemctl daemon-reload &&
     mkdir -p /srv/gh && systemd-run -q --unit fake-github python3 -m http.server 8099 --bind 127.0.0.1 --directory /srv/gh &&
     sh /src/tests/e2e-release.sh /src/$deb $installed good && sh /src/tests/e2e-release.sh /src/$deb 2.0.0~e2e.1 good" \
    || fail "could not make the test releases"
wait_for 'run "python3 -c '\''import urllib.request as u; u.urlopen(\"http://127.0.0.1:8099/releases/latest\")'\''"' || fail "the fake GitHub does not answer"
run "systemctl start hostd-update.service" || fail "the good update failed: $(run 'journalctl -u hostd-update -n 20 --no-pager')"
[ "$(run "dpkg-query -W -f='\${Version}' hostd")" = 2.0.0~e2e.1 ] || fail "the good update was not installed"
run "systemctl start hostd-update.service" || fail "with nothing newer, the update failed"
run "sh /src/tests/e2e-release.sh /src/$deb 2.0.0~e2e.2 broken" || fail "could not make the broken release"
run "systemctl start hostd-update.service" && fail "the broken update was reported healthy"
[ "$(run "dpkg-query -W -f='\${Version}' hostd")" = 2.0.0~e2e.1 ] || fail "the broken update was not rolled back"
wait_for "as_screen 'hostctl apps'" || fail "hostd does not answer after the rollback"

step "after a reboot everything is back with no manual step"
$podman restart -t 5 "$name" >/dev/null
wait_for "as_screen 'systemctl --user is-active hostd.service'" || fail "hostd.service is not active after the reboot"
wait_for "as_screen 'hostctl apps | grep -q \"^e2e \"'" || fail "the API does not answer after the reboot"

step "removing the package disables it"
run "DEBIAN_FRONTEND=noninteractive apt-get remove -y -q hostd >/dev/null 2>&1" || fail "apt remove"
run "test ! -e /etc/systemd/user/default.target.wants/hostd.service" || fail "hostd.service is still enabled"
echo "e2e: ok"
