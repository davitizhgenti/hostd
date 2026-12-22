#!/usr/bin/python3
"""What sway shows, for tests/session.sh: one line of JSON with the app in
front (its key, as hostd's windows.rs makes it), its workspace and whether it
fills the screen, every app's windows by workspace, and each workspace's output."""

import glob
import json
import os
import subprocess

sock = os.environ.get("SWAYSOCK") or sorted(glob.glob(f"/run/user/{os.getuid()}/sway-ipc.*.sock"))[-1]
tree = json.loads(subprocess.run(["swaymsg", "-s", sock, "-t", "get_tree"], capture_output=True, text=True, check=True).stdout)
out = {"front": None, "front_ws": None, "fullscreen": False, "windows": {}, "outputs": {}}


def key(n):
    v = n.get("app_id") or (n.get("window_properties") or {}).get("class") or ""
    return v.lower()


def walk(n, ws=None, output=None):
    if n.get("type") == "output":
        output = n["name"]
    if n.get("type") == "workspace":
        ws = n["name"]
        out["outputs"][ws] = output
    # A window: a container with an app ID or class (its pid is 0 when the app runs in a container).
    if n.get("type") in ("con", "floating_con") and key(n):
        out["windows"].setdefault(key(n), []).append(ws)
        if n.get("focused"):
            out.update(front=key(n), front_ws=ws, fullscreen=n.get("fullscreen_mode") == 1)
    for c in n.get("nodes", []) + n.get("floating_nodes", []):
        walk(c, ws, output)


walk(tree)
print(json.dumps(out, sort_keys=True))
