"""Connects: a channel that is a page (Silk Go's) → Chromium, and the remote's
keys pressed there → the TV. Chromium runs from the start on a workspace of its
own, which sway brings to the front once the programme plays: how a page builds
up is never shown. Its player fills the screen, of which only the video is seen; uBlock
Origin Lite and ADS keep advertisements out."""

import asyncio
import contextlib
import json
import os
import pathlib
import socket
import struct
import time

import core

PORT = 9333  # DevTools, on the container's own loopback
CHROMIUM = ["chromium", "--ozone-platform=wayland", "--no-first-run", "--password-store=basic",
            "--autoplay-policy=no-user-gesture-required", "--hide-crash-restore-bubble", "--load-extension=/ublock",
            "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling", f"--remote-debugging-port={PORT}"]
ADS = ["*://va.myvideo.ge/video/pre/*", "*://open5.myvideo.ge/*"]  # Silk Go's own server: in none of uBlock's lists
EMPTY = (pathlib.Path(__file__).resolve().parent / "empty.html").as_uri()
WINDOW, PLACE = '[app_id="^chrome-_.*_empty.html"]', "hostd:tv page"  # what sway knows its window by; its workspace
STUCK = 12  # seconds: a page that does not play by then is loaded again
# In every frame: the remote's keys go to the TV, not to the page; no pointer. The player fills its frame, and
# the frame its page, in the browser's top layer: over all else there. (Its full screen shows a notice, and takes Esc.)
KEYS = """(() => { const ours = new Set(%s);
  addEventListener('keydown', (e) => { if (!ours.has(e.key)) return;
    e.preventDefault(); e.stopImmediatePropagation(); tvKey(e.key); }, true);
  addEventListener('DOMContentLoaded', () => { const s = document.createElement('style');
    s.textContent = `* { cursor: none !important } html { scrollbar-width: none !important }
      .tv-fill { position: fixed !important; inset: 0 !important; width: 100vw !important; height: 100vh !important;
        max-width: none !important; max-height: none !important; margin: 0 !important; padding: 0 !important;
        border: 0 !important; background: #000 !important; overflow: hidden !important }
      .tv-fill video { width: 100vw !important; height: 100vh !important; max-width: none !important; object-fit: contain }
      .tv-fill :has(video) { opacity: 1 !important }
      .tv-fill :not(video, :has(video)) { display: none !important }`;
    document.head.append(s); });
  window.tvFill = (box) => { if (box.matches('.tv-fill:popover-open')) return;
    document.querySelectorAll('.tv-fill').forEach((x) => { x.classList.remove('tv-fill'); x.removeAttribute('popover'); });
    box.classList.add('tv-fill'); box.popover = 'manual'; box.showPopover();
    const said = document.getElementById('hostd-tv');
    if (said?.matches(':popover-open')) { said.hidePopover(); said.showPopover(); } };
  addEventListener('message', (e) => { if (e.data !== 'tv-fill') return;
    const f = [...document.querySelectorAll('iframe')].find((x) => x.contentWindow === e.source);
    if (f) { tvFill(f); if (parent !== window) parent.postMessage('tv-fill', '*'); } }); })()"""
# The player: all that holds its videos (the programme's and the advertisements'). True: it plays.
PLAYER = """(() => { const v = [...document.querySelectorAll('video')]; if (!v.length || !window.tvFill) return null;
  let box = v[0]; while (box !== document.body && (box === v[0] || !v.every((x) => box.contains(x)))) box = box.parentElement;
  tvFill(box); if (parent !== window) parent.postMessage('tv-fill', '*');
  const seen = v.filter((x) => x.checkVisibility()), on = seen.find((x) => !x.paused && x.readyState > 2);
  if (!on) seen.forEach((x) => x.play().catch(() => {}));
  return Boolean(on); })()"""
# What is over the picture (draw.svg), above all else in the page.
SAY = """(() => { let b = document.getElementById('hostd-tv'); const words = %s;
  if (!b) { b = document.createElement('div'); b.id = 'hostd-tv'; b.popover = 'manual'; document.body.append(b);
    b.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;margin:0;padding:0;' +
      'border:0;background:none;overflow:hidden'; }
  b.innerHTML = words; if (b.matches(':popover-open')) b.hidePopover(); if (words) b.showPopover(); })()"""


def sway(kind, words=""):
    """0: does as told. 1: the workspaces. (sway-ipc(7))"""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(1)
        s.connect(os.environ["SWAYSOCK"])
        s.sendall(b"i3-ipc" + struct.pack("=II", len(words.encode()), kind) + words.encode())
        with s.makefile("rb") as answer:
            size = struct.unpack("=6xII", answer.read(14))[0]
            return json.loads(answer.read(size))


def bring(page):
    """In front: the page, or the TV's own window. Only in place of the other: never over another app."""
    seen = next((w for w in sway(1) if w["focused"]), {})
    if page and "[tv]" in (seen.get("representation") or ""):
        sway(0, f"{WINDOW} focus")  # alone there, it fills the screen
    elif not page and seen.get("name") == PLACE:
        sway(0, '[app_id="^tv$"] focus')


class Web:
    """url: what is asked for; front: whether it is what is seen."""

    def __init__(self, profile, key, started):
        self.profile, self.key, self.started = profile, key, started
        self.url, self.process, self.task, self.socket = "", None, None, None
        self.asked = self.seen = 0.0
        self.script, self.ready = 0, False  # KEYS: a page opened before Chromium has it shows itself, notices and all
        self.frames, self.count, self.said, self.sending = {}, 0, "", set()

    async def start(self):
        """Chromium, with an empty page."""
        sway(0, f'for_window {WINDOW} move container to workspace "{PLACE}"')
        self.process = await asyncio.create_subprocess_exec(
            *CHROMIUM, f"--user-data-dir={self.profile}", f"--app={EMPTY}",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        self.task = asyncio.create_task(self.drive())

    def open(self, url):
        """A page, or none."""
        self.url, self.asked, self.seen, self.said = url, time.monotonic(), 0.0, ""
        if self.ready:
            self.send("Page.navigate", url=url or EMPTY)

    def stuck(self):
        """It does not play, or no longer."""
        return bool(self.url) and time.monotonic() - max(self.asked, self.seen) > STUCK

    async def close(self):
        from tv import stop
        if self.task:
            self.task.cancel()
        if self.process:
            await stop(self.process)

    def send(self, method, **params):
        if self.socket is not None and not self.socket.closed:
            self.count += 1
            task = asyncio.ensure_future(self.socket.send_json({"id": self.count, "method": method, "params": params}))
            self.sending.add(task)
            task.add_done_callback(self.sending.discard)
        return self.count

    def everywhere(self, script):
        return {self.send("Runtime.evaluate", expression=script, contextId=c, returnByValue=True, userGesture=True)
                for c in self.frames}

    def say(self, words):
        if words != self.said:
            self.said = words
            self.send("Runtime.evaluate", expression=SAY % json.dumps(words))

    def set_up(self):
        self.frames = {}
        names = [k for k in core.VERBS if not k.isupper()]
        self.send("Page.enable")
        self.send("Runtime.addBinding", name="tvKey")
        self.send("Runtime.enable")
        self.send("Network.enable")
        self.send("Network.setBlockedURLs", urls=ADS)
        self.script = self.send("Page.addScriptToEvaluateOnNewDocument", source=KEYS % json.dumps(names))

    async def drive(self):
        import aiohttp
        async with aiohttp.ClientSession() as session:
            page = None
            while page is None:
                await asyncio.sleep(0.2)
                with contextlib.suppress(aiohttp.ClientError):
                    async with session.get(f"http://127.0.0.1:{PORT}/json") as answer:
                        page = next((t for t in await answer.json() if t["type"] == "page"), None)
            async with session.ws_connect(page["webSocketDebuggerUrl"], max_msg_size=0) as self.socket:
                self.set_up()
                look = asyncio.create_task(self.look())
                try:
                    async for m in self.socket:
                        self.heard(json.loads(m.data))
                finally:
                    look.cancel()

    def heard(self, e):
        q = e.get("params", {})
        if e.get("id") == self.script and not self.ready:
            self.ready = True
            if self.url:
                self.open(self.url)
        elif e.get("method") == "Runtime.bindingCalled":
            self.key(q["payload"])
        elif e.get("method") == "Runtime.executionContextCreated":
            self.frames[q["context"]["id"]] = q["context"]["origin"]
        elif e.get("method") == "Runtime.executionContextDestroyed":
            self.frames.pop(q["executionContextId"], None)
        elif e.get("method") == "Runtime.executionContextsCleared":
            self.frames.clear()
        elif e.get("result", {}).get("result", {}).get("value") is True and self.url:
            self.seen = time.monotonic()
            self.started()

    async def look(self):
        """Until it plays, and while it does: the player fills the screen."""
        while True:
            await asyncio.sleep(0.25 if self.url and not self.seen else 1)
            if self.url:
                self.everywhere(PLAYER)
