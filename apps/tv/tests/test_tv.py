"""The TV app itself (mpv, Chromium) on a headless sway: keys in as the remote's,
and what is on the screen out. OUT=folder keeps pictures of it."""

import contextlib
import functools
import http.server
import json
import os
import pathlib
import socket
import subprocess
import tempfile
import threading
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
RUN = pathlib.Path(tempfile.mkdtemp())
SIZE = os.environ.get("SIZE", "1360x768")
ENV = {**os.environ, "XDG_RUNTIME_DIR": str(RUN), "WAYLAND_DISPLAY": "wayland-1", "WLR_BACKENDS": "headless", "HOME": str(RUN),
       "WLR_RENDERER": "pixman", "WLR_LIBINPUT_NO_DEVICES": "1", "PYTHONDONTWRITEBYTECODE": "1"}
# A page as an operator's: its player in a frame of its own, with an advertisement over the picture,
# beside a header that lies over things.
PAGE = """<body style="margin:0;background:#ddd">
<header style="position:fixed;z-index:999;width:100%;background:#ff0">Header</header>
<main style="transform:translateX(9px);padding:99px"><iframe src=player.html width=400 height=300></iframe></main>"""
PLAYER = """<body><div style="width:300px"><div><video src=green.mp4 loop width=200></video></div><video></video>
<div style="position:fixed;inset:0;z-index:9;background:#f0f"><iframe srcdoc="An advertisement"></iframe></div></div>
<script>addEventListener('keydown', () => document.body.replaceChildren('the page took a key'))</script>"""


def until(what, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with contextlib.suppress(OSError, ValueError, subprocess.CalledProcessError):
            if v := what():
                return v
        time.sleep(0.05)
    return None


def mpv(name):
    """A property of mpv, asked as another program would."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(2)
        s.connect("/tmp/tv-mpv")
        s.sendall(json.dumps({"command": ["get_property", name], "request_id": 7}).encode() + b"\n")
        for line in s.makefile():
            if (e := json.loads(line)).get("request_id") == 7:
                return e.get("data")


def press(*keys):
    """wtype's keyboard is there only while it runs: long enough for the window to have noticed it."""
    for k in keys:
        subprocess.run(["wtype", "-s", "200", "-k", k, "-s", "50"], env=ENV, check=True)
        time.sleep(0.12)


def picture(name):
    """The screen; kept in OUT."""
    file = pathlib.Path(os.environ.get("OUT", str(RUN))) / f"{name}-{SIZE}.png"
    subprocess.run(["grim", str(file)], env=ENV, check=True)
    return file


def rgb(file, x, y):
    """What a place on the screen (0 to 1) is mostly."""
    w, h = map(int, SIZE.split("x"))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(file), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    dot = raw[(int(h * y) * w + int(w * x)) * 3:][:3]
    return "black" if max(dot) < 45 else ("red", "green", "blue")[dot.index(max(dot))] if max(dot) > 1.7 * min(dot) else "grey"


def color(file):
    """What the whole screen is, if it is one: near its corners, and its middle."""
    names = {rgb(file, x, y) for x, y in (
        (0.4, 0.01), (0.95, 0.03), (0.11, 0.11), (0.89, 0.11), (0.6, 0.89), (0.89, 0.89), (0.5, 0.5))}
    return names.pop() if len(names) == 1 else None


def sway():
    return {**ENV, "SWAYSOCK": str(next(RUN.glob("sway-ipc*")))}


def windows():
    tree = json.loads(subprocess.run(["swaymsg", "-t", "get_tree"], env=sway(),
                                     capture_output=True, check=True).stdout)

    def walk(n):
        return ([(n["app_id"], n["fullscreen_mode"])] if n.get("app_id") else []) + [
            w for c in n["nodes"] + n["floating_nodes"] for w in walk(c)]
    return walk(tree)


class Television(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Files(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *_):
                pass
        pathlib.Path("/ch/page.html").write_text(PAGE)
        pathlib.Path("/ch/player.html").write_text(PLAYER)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 8000), functools.partial(Files, directory="/ch"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        (RUN / "sway").write_text(f"output HEADLESS-1 resolution {SIZE}\ndefault_border none\nseat * hide_cursor 100\n")
        cls.sway = subprocess.Popen(["sway", "-c", str(RUN / "sway")], env=ENV, stderr=subprocess.DEVNULL)
        until(lambda: (RUN / "wayland-1").exists())

    @classmethod
    def tearDownClass(cls):
        cls.sway.kill()

    def setUp(self):
        self.data = pathlib.Path(tempfile.mkdtemp())
        base = "http://127.0.0.1:8000/"
        listed = [(1, "Rustavi 2", "web", "page.html"), (2, "Imedi", "stream", "red.mp4"), (4, "Formula", "stream", "blue.mp4"),
                  (9, "Dead", "stream", "none.mp4")]
        listed += [(20 + n, f"World service number {n}", "stream", "green.mp4") for n in range(8)]
        (self.data / "channels.toml").write_text("".join(
            f'[[channel]]\nnumber = {n}\nname = "{name}"\n{kind} = "{base}{file}"\n' for n, name, kind, file in listed))

    def start(self):
        self.app = subprocess.Popen(["python3", str(HERE / "tv.py")], env={**sway(), "TV_DATA": str(self.data)})
        self.addCleanup(self.end)

    def end(self):
        self.app.terminate()
        self.assertEqual(self.app.wait(5), 0, "it stops when asked")

    def on(self, file, seconds=12):
        return until(lambda: str(mpv("path")).endswith(file) and (mpv("time-pos") or 0) > 0.2, seconds)

    def test_zapping(self):
        self.start()
        self.assertTrue(self.on("red.mp4"), "the first time: the first channel that is no page")
        self.assertEqual(windows(), [("tv", 1)])
        picture("banner")
        press("Up")
        self.assertTrue(self.on("blue.mp4"))
        press("Escape")
        self.assertTrue(self.on("red.mp4"), "back: the channel before")
        press("4")
        time.sleep(0.2)
        picture("number")
        self.assertTrue(self.on("blue.mp4"), "a number, after a moment")
        press("XF86Back")
        self.assertTrue(self.on("red.mp4"), "the phone's Back")
        press("Return")
        time.sleep(0.5)
        press("Down")
        time.sleep(0.2)
        picture("list")
        press("Return")
        self.assertTrue(self.on("blue.mp4"))
        self.assertEqual((self.data / "last").read_text(), "4")

    def test_it_opens_where_it_was_left_and_waits_for_a_dead_channel(self):
        (self.data / "last").write_text("9")
        self.start()
        self.assertTrue(until(lambda: mpv("idle-active")))
        time.sleep(9)
        picture("lost")
        pathlib.Path("/ch/none.mp4").symlink_to("/ch/green.mp4")
        self.assertTrue(self.on("none.mp4"), "it is back: it plays by itself")
        press("Down")
        self.assertTrue(self.on("blue.mp4"))

    def test_a_channel_that_is_a_page(self):
        self.start()
        self.assertTrue(self.on("red.mp4"))
        self.assertTrue(until(lambda: len(windows()) == 2), "Chromium waits, unseen")
        time.sleep(2)
        self.assertEqual(color(picture("page-waits")), "red")
        press("1")
        press("Return")
        seen, end = [], time.monotonic() + 15
        while time.monotonic() < end and (not seen or seen[-1] != "green"):
            seen.append(color(picture("page")))
        self.assertEqual(seen[-1], "green", "its player fills the screen")
        self.assertLessEqual({c for c in seen if c}, {"red", "black", "green"}, "how it builds up is not seen")
        time.sleep(0.5)
        picture("page-banner")
        press("Return")
        time.sleep(0.6)
        self.assertEqual(rgb(picture("page-list"), 0.9, 0.5), "green", "the list is over the picture, which goes on")
        self.assertEqual(rgb(picture("page-list"), 0.3, 0.02), "black")
        press("Escape")
        time.sleep(0.4)
        self.assertEqual(color(picture("page-again")), "green", "closing the list leaves the channel on")
        press("4")
        time.sleep(0.3)
        picture("page-number")
        press("Return")
        self.assertTrue(self.on("blue.mp4", 2), "its keys reach the TV, and away is quick")
        time.sleep(0.3)
        self.assertEqual(color(picture("page-left")), "blue")
        press("Escape")
        press("Up")
        self.assertTrue(self.on("red.mp4", 2), "passed on the way: not opened")


if __name__ == "__main__":
    unittest.main()
