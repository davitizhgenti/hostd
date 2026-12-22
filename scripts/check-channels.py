#!/usr/bin/env python3
"""Asks every stream of apps/tv/channels.toml for a picture, as the TV would,
and prints which came and how sharp. Runs in the TV's own image (make channels)."""

import concurrent.futures
import pathlib
import re
import subprocess
import sys

TV = pathlib.Path(__file__).resolve().parent.parent / "apps" / "tv"
sys.path.insert(0, str(TV))
import core  # noqa: E402


def look(channel):
    if channel.web:
        return channel, "a page: look at it on the TV"
    try:
        out = subprocess.run(
            ["mpv", "--no-config", "--ao=null", "--vo=null", "--untimed", "--frames=5", "--ytdl=no", "--network-timeout=10",
             "--hls-bitrate=8000000", "--msg-level=cplayer=info", channel.url],
            capture_output=True, text=True, timeout=40)
    except subprocess.TimeoutExpired:
        return channel, None
    height = re.search(r"● Video.*?\d+x(\d+)", out.stdout)
    return channel, f"{height[1]}p" if out.returncode == 0 and height else None


def main():
    listed, _ = core.channels((TV / "channels.toml").read_text())
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        seen = list(pool.map(look, listed))
    for channel, answer in seen:
        print(f"{channel.number:3}  {channel.name:24} {answer or 'DOES NOT PLAY'}")
    return 0 if all(answer for _, answer in seen) else 1


if __name__ == "__main__":
    sys.exit(main())
