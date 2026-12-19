#!/usr/bin/env python3
"""Checks the app folders (apps/*) the way the machine will read them:
Podman's own Quadlet generator turns them into units without an error, and
every health check it generates is valid /bin/sh (a quote Quadlet drops makes
a container "unhealthy" forever while it serves fine: v1's bug). Skipped where
Podman's Quadlet is older than 5.2 (no .build files); the e2e test runs it on
Debian 13."""

import os
import pathlib
import re
import shlex
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
QUADLET = "/usr/libexec/podman/quadlet"


def podman_version():
    try:
        out = subprocess.run(["podman", "--version"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return ()
    m = re.search(r"(\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else ()


def usable():
    return os.path.exists(QUADLET) and podman_version() >= (5, 2)


def selftest():
    """The check must catch a broken folder (v1's quoting bug): run it on
    tests/bad-apps and require it to fail."""
    if not usable():
        print("check-apps: self-test skipped (needs Podman 5.2+ and its Quadlet generator)")
        return 0
    if main(["check-apps", str(ROOT / "tests" / "bad-apps")]) == 0:
        print("check-apps: SELF-TEST FAILED: tests/bad-apps passed, so the check catches nothing")
        return 1
    print("check-apps: self-test ok (the broken folder is caught)")
    return 0


def main(argv):
    if not usable():
        print("check-apps: skipped (needs Podman 5.2+ and its Quadlet generator)")
        return 0
    base = pathlib.Path(argv[1]).resolve() if len(argv) > 1 else ROOT / "apps"
    folders = sorted(p for p in base.iterdir() if p.is_dir())
    env = dict(os.environ, QUADLET_UNIT_DIRS=":".join(map(str, folders)))
    run = subprocess.run([QUADLET, "-dryrun", "-user"], capture_output=True, text=True, env=env)
    errors = [line for line in run.stderr.splitlines() if "Loading source" not in line]
    if run.returncode != 0 or errors:
        print("check-apps: Quadlet could not read the apps:", *errors, sep="\n  ")
        return 1
    bad, checked = [], 0
    for line in run.stdout.splitlines():
        if not line.startswith("ExecStart=") or "--health-cmd" not in line:
            continue
        words = shlex.split(line.split("=", 1)[1])
        cmd = words[words.index("--health-cmd") + 1]
        checked += 1
        if not cmd.startswith("[") and subprocess.run(["sh", "-n", "-c", cmd], capture_output=True).returncode != 0:
            bad.append(cmd)
    for cmd in bad:
        print(f"check-apps: this health check is not valid /bin/sh after Quadlet: {cmd}")
    units = run.stdout.count("---") // 2
    print(f"check-apps: {units} units from {len(folders)} folders, {checked} health checks: {'ok' if not bad else 'FAILED'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv))
