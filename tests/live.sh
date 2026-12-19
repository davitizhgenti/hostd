#!/bin/sh
# hostd against the user's own systemd: a desktop entry in a scratch data
# directory is listed, started as a real transient unit, and stopped.
set -eu
bin=$(cd "$1" && pwd)
tmp=$(mktemp -d)
sock="$XDG_RUNTIME_DIR/hostd-live-$$.sock"
cleanup() { kill "$pid" 2>/dev/null || true; systemctl --user stop hostd-hostd-livetest.service 2>/dev/null || true; rm -rf "$tmp"; }
trap cleanup EXIT
mkdir -p "$tmp/data/applications"
printf '[Desktop Entry]\nName=Live test\nExec=sleep 300\n' > "$tmp/data/applications/hostd-livetest.desktop"
export XDG_DATA_HOME="$tmp/data" XDG_DATA_DIRS="$tmp/none" XDG_CONFIG_HOME="$tmp/config" HOSTD_SOCKET="$sock"
"$bin/hostd" 2>"$tmp/log" & pid=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -S "$sock" ] && break; sleep 0.2; done
fail() { echo "live: $*" >&2; cat "$tmp/log" >&2; exit 1; }
"$bin/hostctl" apps | grep -q '^hostd-livetest ' || fail "the desktop entry is not listed"
"$bin/hostctl" open hostd-livetest >/dev/null || fail "open failed"
[ "$(systemctl --user is-active hostd-hostd-livetest.service)" = active ] || fail "the unit is not active"
"$bin/hostctl" ps | grep -q 'hostd-livetest .*running' || fail "hostctl ps does not show it running"
"$bin/hostctl" close hostd-livetest >/dev/null || fail "close failed"
sleep 0.5
[ "$(systemctl --user is-active hostd-hostd-livetest.service || true)" != active ] || fail "the unit is still active"
echo "live: ok"
