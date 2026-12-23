#!/bin/sh
# The TV's session end to end, before it reaches the TV: the .deb on a Debian 13
# container booted with systemd, sway on a headless output, hostd and the shell
# as the screen user runs them, and real windows (foot: Wayland; xeyes: X11).
# Each app opens on a workspace of its own, in front and full screen; an app's
# second window does not take the front; switching brings an app back; closing
# takes its window away quickly (CLOSE_MS) and hostd forgets it. The shell must
# run without an error.
set -eu
podman=${1:-podman}
CLOSE_MS=${CLOSE_MS:-1500}  # closing an app: its window gone within this
OPEN_S=10
cd "$(dirname "$0")/.."
deb=$(ls dist/hostd_*.deb | tail -1)
name=hostd-session
$podman build -q -t hostd-session -f tests/session.Containerfile tests >/dev/null
$podman rm -f "$name" >/dev/null 2>&1 || true
$podman run -d --name "$name" --systemd=always -v "$PWD:/src:ro" hostd-session >/dev/null
[ -n "${KEEP:-}" ] || trap '$podman rm -f "$name" >/dev/null 2>&1' EXIT  # KEEP=1: left running after, to look into
run() { $podman exec "$name" sh -c "$1"; }
as_screen() { run "runuser -u screen -- env XDG_RUNTIME_DIR=/run/user/\$(id -u screen) sh -c '$1'"; }
step() { echo "session: $*"; }
fail() {
    echo "session: FAILED: $*" >&2
    as_screen 'python3 /src/tests/session-tree.py' >&2 || true
    as_screen 'journalctl --user --no-pager -n 30 -o cat' >&2 || true
    exit 1
}
wait_for() { for _ in $(seq 1 $((OPEN_S * 10))); do if eval "$1" >/dev/null 2>&1; then return 0; fi; sleep 0.1; done; return 1; }
tree() { as_screen 'python3 /src/tests/session-tree.py'; }
field() { tree | python3 -c "import json,sys; v=json.load(sys.stdin)$1; print(v if not isinstance(v,(list,dict)) else json.dumps(v))"; }
now_ms() { date +%s%3N; }

wait_for "run 'systemctl is-system-running --wait'" || true
step "install $(basename "$deb"), the screen user's hostd and a headless sway"
run "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -q /src/$deb >/tmp/apt.log 2>&1" \
    || { run "tail -30 /tmp/apt.log"; fail "apt could not install the package"; }
# The internet does not answer at first (the last step lets it).
run "cp /etc/hosts /tmp/hosts && echo 127.0.0.1 network-test.debian.org >> /etc/hosts"
run "loginctl enable-linger screen"
wait_for "as_screen 'test -S \$XDG_RUNTIME_DIR/hostd.sock'" || fail "hostd did not start"
as_screen 'mkdir -p ~/.config/sway ~/.config/systemd/user ~/.local/share/applications
    printf "include /usr/share/hostd/sway.conf\noutput HEADLESS-1 resolution 1920x1080\n" > ~/.config/sway/config
    printf "[Unit]\nDescription=sway, headless\n[Service]\nEnvironment=WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=sway\nExecStart=/usr/bin/sway\n" > ~/.config/systemd/user/sway.service
    printf "[Desktop Entry]\nName=Eyes\nExec=xeyes\nStartupWMClass=XEyes\n" > ~/.local/share/applications/xeyes.desktop
    systemctl --user daemon-reload && systemctl --user start sway.service'
wait_for "as_screen 'ls \$XDG_RUNTIME_DIR/sway-ipc.*.sock'" || fail "sway did not start"
wait_for "as_screen 'systemctl --user is-active hostd-shell.service'" || fail "the shell did not start"
# hostd follows sway's windows once sway is up (it looks every 2 s): windows there before are left as they are.
wait_for "run 'pgrep -u screen -f \"swaymsg.*subscribe\"'" || fail "hostd does not follow sway's windows"
wait_for "as_screen 'hostctl apps | grep -q \"^xeyes \"'" || fail "the test apps are not listed"
as_screen 'hostctl apps | grep -q "^foot "' || fail "foot is not listed"

step "an app opens on its own workspace, in front and full screen"
as_screen 'hostctl open foot' >/dev/null || fail "open foot"
wait_for "test \"\$(field '[\"front\"]')\" = foot" || fail "foot did not come to the front"
[ "$(field '["front_ws"]')" = "hostd:foot" ] || fail "foot is not on its own workspace"
[ "$(field '["fullscreen"]')" = True ] || fail "foot does not fill the screen"
wait_for "as_screen 'hostctl ps' | grep -q '^foot .*running'" || fail "hostd does not list foot as running"

step "a second app takes the front on its own workspace; the first is out of sight"
as_screen 'hostctl open xeyes' >/dev/null || fail "open xeyes"
wait_for "test \"\$(field '[\"front\"]')\" = xeyes" || fail "xeyes did not come to the front"
[ "$(field '["front_ws"]')" = "hostd:xeyes" ] || fail "xeyes is not on its own workspace"
[ "$(field '["fullscreen"]')" = True ] || fail "xeyes does not fill the screen"
[ "$(field '["windows"]["foot"]')" = '["hostd:foot"]' ] || fail "foot left its workspace"

step "an app's second window joins it without taking the front"
as_screen 'export SWAYSOCK=$(ls $XDG_RUNTIME_DIR/sway-ipc.*.sock); swaymsg -q exec foot'
wait_for "test \"\$(field '[\"windows\"][\"foot\"]')\" = '[\"hostd:foot\", \"hostd:foot\"]'" || fail "foot's second window is not with its first"
[ "$(field '["front"]')" = xeyes ] || fail "foot's second window took the front from xeyes"

step "opening a running app, or switching to it, brings it back"
as_screen 'hostctl switch foot' >/dev/null || fail "switch foot"
wait_for "test \"\$(field '[\"front_ws\"]')\" = hostd:foot" || fail "switch did not bring foot's workspace back"
as_screen 'hostctl open xeyes' >/dev/null || fail "open xeyes again"
wait_for "test \"\$(field '[\"front\"]')\" = xeyes" || fail "opening the running xeyes did not bring it back"
[ "$(as_screen 'pgrep -c -u screen xeyes')" = 1 ] || fail "opening a running app started it again"

step "closing an app takes its window away within ${CLOSE_MS} ms, and hostd forgets it"
for app in xeyes foot; do
    t0=$(now_ms)
    as_screen "hostctl close $app" >/dev/null || fail "close $app"
    wait_for "test \"\$(field '[\"windows\"].get(\"$app\")')\" = None" || fail "$app's windows are still there"
    took=$(( $(now_ms) - t0 ))
    echo "session:   $app closed in ${took} ms"
    [ "$took" -le "$CLOSE_MS" ] || fail "closing $app took ${took} ms (more than ${CLOSE_MS})"
    wait_for "! as_screen 'hostctl ps' | grep -q '^$app '" || fail "hostd still lists $app"
done

step "screens: kanshi runs; a window of no known app (the TV's mirror) is left alone; apps still open on the TV"
run "pgrep -u screen -x kanshi" >/dev/null || fail "kanshi is not running (its config: /usr/share/hostd/kanshi.conf)"
as_screen 'export SWAYSOCK=$(ls $XDG_RUNTIME_DIR/sway-ipc.*.sock); swaymsg -q create_output && swaymsg -q exec "wl-mirror --fullscreen-output HEADLESS-2 HEADLESS-1"'
wait_for "test \"\$(field '[\"windows\"].get(\"at.yrlf.wl_mirror\")')\" != None" || fail "the mirror window did not open"
case "$(field '["windows"]["at.yrlf.wl_mirror"][0]')" in hostd:*) fail "hostd moved the mirror into a workspace of its own";; esac
as_screen 'hostctl open xeyes' >/dev/null || fail "open xeyes with the mirror on"
wait_for "test \"\$(field '[\"front\"]')\" = xeyes" || fail "xeyes did not come to the front with the mirror on"
[ "$(field '["outputs"]["hostd:xeyes"]')" = HEADLESS-1 ] || fail "xeyes is not on the TV (HEADLESS-1)"
as_screen 'hostctl close xeyes' >/dev/null

step "the connection: a cable with no internet behind it is told apart from one with"
net() { as_screen 'python3 /src/tests/session-net.py'; }
wait_for 'test "$(net)" = "cable False"' || fail "no internet, but hostd says: $(net)"
run "cat /tmp/hosts > /etc/hosts"
wait_for 'test "$(net)" = "cable True"' || fail "the internet is back, but hostd says: $(net)"

step "the shell ran without an error"
errors=$(as_screen 'journalctl --user -u hostd-shell --no-pager -o cat' | grep -iE "traceback|error|qml: .*warning" || true)
[ -z "$errors" ] || fail "the shell logged: $errors"
step "ok"
