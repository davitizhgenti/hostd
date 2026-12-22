"""Connects: core.py (what a television does) → mpv, over its JSON IPC: the
stream, the keys, and what is drawn on the picture (draw.py); and for a channel
that is a page, Chromium (web.py), unseen until it plays."""

import asyncio
import contextlib
import json
import os
import pathlib
import signal
import sys
import time

import core
import draw
from web import Web, bring

HERE, DATA = pathlib.Path(__file__).resolve().parent, pathlib.Path(os.environ.get("TV_DATA", "/data"))
IPC = "/tmp/tv-mpv"
RETRY, HUNG = 3, 20  # seconds: a stream that ended is asked for again; one that never starts too
SETTLE = 0.4  # a page is opened once no other channel is asked for: those passed on the way are not
MPV = ["mpv", "--no-config", "--idle=yes", "--force-window=immediate", "--fullscreen", "--wayland-app-id=tv", "--title=TV",
       f"--input-ipc-server={IPC}", "--osc=no", "--load-scripts=no", "--ytdl=no", "--osd-level=0", "--sid=no",
       "--no-input-builtin-bindings", "--input-conf=/dev/null", "--input-gamepad=yes", "--input-cursor=no",
       "--cursor-autohide=always", "--ao=pulse,null", "--hwdec=auto-safe", "--network-timeout=10", "--hls-bitrate=8000000",
       "--cache-secs=20", "--demuxer-max-back-bytes=1MiB", "--msg-level=all=warn", "--really-quiet=no"]


class App:
    def __init__(self, listed, note="", clock=time.monotonic):
        last = None
        with contextlib.suppress(OSError, ValueError):
            last = int((DATA / "last").read_text())
        self.tv, self.clock = core.Tv(listed, last), clock
        self.note, self.note_until = note, clock() + 15
        self.web = Web(DATA / "web", self.key, self.started)
        self.mpv = self.pipe = None
        self.height, self.size, self.drawn = 0, (16, 9), None
        self.again = 0.0  # when the stream is asked for again; 0: it plays
        self.front = False  # a page is what is seen
        self.wake = asyncio.Event()
        self.done = asyncio.Event()

    # --- keys, and what they lead to ---

    def key(self, name):
        if self.tv.key(name, self.clock()):
            self.tuned()
        self.wake.set()

    def tuned(self):
        """The TV's own window is in front at once, with the channel's name; what was on is off."""
        self.again, self.height = self.clock() + (SETTLE if self.tv.current.web else 0), 0
        if self.tv.current.web:
            self.tell("stop")
        if self.web.url:
            self.web.open("")
        with contextlib.suppress(OSError):
            (DATA / "last").write_text(str(self.tv.current.number))

    def started(self):
        self.tv.started(self.clock())
        self.again = 0
        self.wake.set()

    # --- mpv ---

    async def open_mpv(self):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(IPC)
        self.mpv = await asyncio.create_subprocess_exec(*MPV)
        for _ in range(100):
            with contextlib.suppress(OSError):
                reader, self.pipe = await asyncio.open_unix_connection(IPC, limit=2**22)
                break
            await asyncio.sleep(0.05)
        else:
            raise OSError("mpv did not start")
        self.reading = asyncio.create_task(self.read(reader))
        for name in ("height", "osd-dimensions", "paused-for-cache"):
            self.tell("observe_property", 1, name)
        for name in core.VERBS:
            if name.isupper() or len(name) == 1 or name.startswith("KP"):
                self.tell("keybind", name, f"script-message tv {name}")

    def tell(self, *command, **named):
        if self.pipe is not None:
            self.pipe.write((json.dumps({"command": named or list(command)}) + "\n").encode())

    async def read(self, reader):
        while line := await reader.readline():
            e = json.loads(line)
            kind, data = e.get("event"), e.get("data")
            if kind == "client-message" and e["args"][0] == "tv":
                self.key(e["args"][1])
            elif kind == "playback-restart":
                self.started()
            elif kind == "end-file" and e.get("reason") in ("eof", "error"):
                self.tv.ended()
                self.again = self.clock() + RETRY
            elif e.get("name") == "height":
                self.height = data or 0
            elif e.get("name") == "osd-dimensions" and data and data.get("h"):
                self.size = (data["w"], data["h"])
            elif e.get("name") == "paused-for-cache" and data is not None and not self.again:
                if data:  # the network is behind: not answering, if it lasts
                    self.tv.asked = self.clock()
                    self.tv.ended()
                else:
                    self.started()
            self.wake.set()
        self.done.set()  # its window was closed: so is the TV

    # --- the screen follows the channel ---

    def follow(self):
        """What the channel is, is asked for: once, and again while it does not answer."""
        now, channel = self.clock(), self.tv.current
        if channel.web:
            if self.web.stuck():
                self.tv.ended()
            if self.web.stuck() or (self.again and now >= self.again and not self.web.url):
                self.web.open(channel.url)
        elif self.again and now >= self.again:
            self.again = now + HUNG
            self.tell("loadfile", channel.url)
        front = channel.web and self.tv.playing
        if front != self.front:
            self.front, self.drawn, self.web.said = front, None, ""
        if self.web.process:  # asked each time: the menu brings the TV back by its own window
            try:
                bring(front)
            except (OSError, KeyError, ValueError) as e:
                print(f"tv: sway: {e!r}", file=sys.stderr)

    def redraw(self):
        now = self.clock()
        view = self.tv.view(now)
        width = round(draw.HEIGHT * self.size[0] / self.size[1])
        shapes = draw.draw(view, width, time.strftime("%H:%M"), self.height, self.note if now < self.note_until else "")
        if self.front:
            self.web.say(draw.svg(shapes, width))
        elif shapes != self.drawn:
            self.drawn = shapes
            self.tell(name="osd-overlay", id=1, format="ass-events", data=draw.ass(shapes), res_x=width, res_y=draw.HEIGHT)
        return bool(view.rows) and view.slide < 1

    async def run(self):
        await self.open_mpv()
        self.tuned()
        self.tv.asked = self.clock()
        pages = any(c.web for c in self.tv.listed)
        while not self.done.is_set():
            self.wake.clear()
            if self.tv.tick(self.clock()):
                self.tuned()
            self.follow()
            sliding = self.redraw()
            if pages and (self.tv.current.web or self.tv.playing):  # after the first picture: not to hold it up
                pages = False
                await self.web.start()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.wake.wait(), 0.02 if sliding else 0.1 if self.again else 0.25)
        self.reading.cancel()
        await asyncio.gather(self.web.close(), stop(self.mpv))


async def stop(process):
    """Asks a program to end, and ends it if it does not."""
    with contextlib.suppress(ProcessLookupError):
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 1)
        except TimeoutError:
            process.kill()
            await process.wait()


async def listed():
    """The owner's channels if there are any, else the shipped ones; and what is wrong with the owner's."""
    own = DATA / "channels.toml"
    if own.exists():
        try:
            found, playlist = core.channels(own.read_text())
            if playlist:
                found += core.playlist(await fetch(playlist))
            return found or core.channels((HERE / "channels.toml").read_text())[0], ""
        except (core.Problem, OSError) as e:
            print(f"tv: {e}", file=sys.stderr)
            return core.channels((HERE / "channels.toml").read_text())[0], str(e)
    return core.channels((HERE / "channels.toml").read_text())[0], ""


async def fetch(playlist):
    if not playlist.startswith(("http://", "https://")):
        return (DATA / playlist).read_text()
    import aiohttp
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s, s.get(playlist) as answer:
            answer.raise_for_status()
            return await answer.text()
    except (aiohttp.ClientError, TimeoutError) as e:
        raise core.Problem(f"The playlist did not load: {e}") from e


async def main():
    app = App(*await listed())
    for s in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(s, lambda: (app.done.set(), app.wake.set()))
    await app.run()


if __name__ == "__main__":
    asyncio.run(main())
