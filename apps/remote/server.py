"""Connects: browsers on the home network (HTTP and a WebSocket) → input
devices of this machine (uinput), one for each browser while it is connected.
What may connect and what a message means: core.py. The page: page/."""

import asyncio
import contextlib
import glob
import json
import os
import pathlib
import signal
import socket
import sys
import time

import core
import segno
from aiohttp import WSCloseCode, web

HERE = pathlib.Path(__file__).resolve().parent
PAGE, FONTS = HERE / "page", pathlib.Path("/usr/share/fonts/opentype/inter")
DEVICES = pathlib.Path(os.environ.get("REMOTE_DATA", "/data")) / "devices.json"
PORT, STATUS_PORT, FULL_PORT = 8890, 8891, 8893  # the page; its status (this machine only); the page over HTTPS (Caddyfile)
COOKIE, YEAR = "remote", 365 * 24 * 3600
HEARTBEAT = 2.5  # seconds: a browser that says nothing for about that long is gone, and what it held is let go
AWAY = 600  # a device gone for less is not announced again: phones sleep
CSP = "default-src 'self'; connect-src 'self' ws: wss:; img-src 'self' data:; frame-ancestors 'none'"


class Input:
    """A mouse and keyboard plugged into this machine (uinput)."""

    def __init__(self, name):
        from evdev import UInput, UInputError, ecodes

        class Device(UInput):  # its /dev/input node is sway's to read: here it is only written to
            def _find_device(self, _fd):
                return None

        self.codes = ecodes.ecodes
        code = self.codes.__getitem__
        try:
            self.device = Device({code("EV_KEY"): [code(k) for k in {*core.KEYS.values(), *core.BUTTONS.values()}],
                                  code("EV_REL"): [code(a) for a in core.AXES]},
                                 name="hostd remote", vendor=0x6864, product=1, bustype=code("BUS_VIRTUAL"), phys=name)
        except UInputError as e:  # not there, or not this user's (yet)
            raise OSError(str(e)) from e

    async def write(self, events):
        for i, (kind, what, value) in enumerate(events):
            if kind == "TEXT":
                await self.text(what)
                continue
            self.device.write(self.codes["EV_" + kind], self.codes[what], value)
            if kind == "KEY" or i == len(events) - 1:
                self.device.syn()
            if i % 16 == 15:
                await asyncio.sleep(0.004)  # a long text: sway reads along, and loses nothing

    @staticmethod
    async def text(text):
        """What no key types (ა, é, 🙂): wtype, on the session's display."""
        displays = [p for p in glob.glob(os.environ.get("XDG_RUNTIME_DIR", "") + "/wayland-*") if not p.endswith(".lock")]
        if displays:
            await run("wtype", "--", text, WAYLAND_DISPLAY=max(displays, key=os.path.getmtime))

    def close(self):
        self.device.close()


async def run(*command, **env):
    """A command's output; one that fails says so in the journal and is not waited for long."""
    try:
        p = await asyncio.create_subprocess_exec(*command, env={**os.environ, **env}, stdout=asyncio.subprocess.PIPE)
        out, _ = await asyncio.wait_for(p.communicate(), 5)
        return out.decode().strip()
    except (OSError, TimeoutError) as e:
        print(f"remote: {command[0]}: {e}", file=sys.stderr)
        return ""


async def notify(summary, body="", seconds=8):
    """A notice on the TV, as any program's (the shell draws it)."""
    await run("notify-send", "-a", "Remote", "-t", str(seconds * 1000), summary, body)


def address():
    """This machine's address on the home network (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class Remote:
    def __init__(self, make=Input, tell=notify, clock=time.monotonic, file=DEVICES):
        self.make, self.tell, self.clock, self.file = make, tell, clock, file
        self.name = socket.gethostname().split(".")[0]
        self.open = {}  # WebSocket → the ID of its device
        self.gone, self.asked = {}, -60.0  # ID → when it left; when the code was last put on the TV
        self.tasks = set()
        saved = {}
        with contextlib.suppress(FileNotFoundError):
            saved = json.loads(file.read_text())
        self.pairing = core.Pairing(saved, clock())

    def app(self):
        app = web.Application(middlewares=[self.guard], client_max_size=4096)
        app.add_routes([web.get("/", self.index), web.get("/ws", self.socket), web.post("/pair", self.pair),
                        web.get("/devices", self.devices), web.delete("/devices/{id}", self.forget)])
        if FONTS.is_dir():
            app.router.add_static("/fonts", FONTS)
        app.router.add_static("/", PAGE)
        return app

    def status_app(self):
        app = web.Application(middlewares=[self.guard])
        app.add_routes([web.get("/status", self.status)])
        return app

    @web.middleware
    async def guard(self, request, handler):
        if not core.trusted(request.headers.get("Host"), request.headers.get("Origin"), self.name):
            raise web.HTTPForbidden(text="This is the TV's remote: open it by the TV's address.")
        answer = await handler(request)
        if not answer.prepared:
            answer.headers.update({"Content-Security-Policy": CSP, "Cache-Control": "no-cache",
                                   "X-Content-Type-Options": "nosniff"})
        return answer

    def soon(self, work):
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def who(self, request):
        return self.pairing.who(request.cookies.get(COOKIE))

    def save(self):
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps(self.pairing.devices))
        new.chmod(0o600)
        new.replace(self.file)

    async def index(self, _request):
        return web.FileResponse(PAGE / "index.html")

    # --- connecting for the first time ---

    def show_code(self, name):
        """The code on the TV, for whoever opened the page there."""
        now = self.clock()
        if now - self.asked >= 10:
            self.asked = now
            self.soon(self.tell(f"Remote code: {self.pairing.fresh(now)[1]}", f"{name} wants to connect", 60))

    async def pair(self, request):
        try:
            what = await request.json()
        except ValueError:
            what = None
        if not isinstance(what, dict):
            raise web.HTTPBadRequest
        name = core.device_name(request.headers.get("User-Agent"))
        if what.get("again"):
            self.show_code(name)
            return web.json_response({"text": ""}, status=202)
        token, said = self.pairing.attempt(what, name, self.clock())
        if token is None:
            return web.json_response({"text": said}, status=403)
        self.save()
        answer = web.json_response({"text": ""})
        answer.set_cookie(COOKIE, token, max_age=YEAR, httponly=True, samesite="Strict", path="/")
        return answer

    async def devices(self, request):
        me = self.who(request)
        if me is None:
            raise web.HTTPForbidden
        return web.json_response([{"id": i, "name": d["name"], "here": i == me} for i, d in self.pairing.devices.items()])

    async def forget(self, request):
        if self.who(request) is None:
            raise web.HTTPForbidden
        device = request.match_info["id"]
        if self.pairing.devices.pop(device, None):
            self.save()
        for ws in [w for w, i in self.open.items() if i == device]:
            await ws.close(code=WSCloseCode.POLICY_VIOLATION)
        return web.json_response({})

    # --- a connected device ---

    async def socket(self, request):
        ws = web.WebSocketResponse(heartbeat=HEARTBEAT, max_msg_size=8192, compress=False)
        await ws.prepare(request)
        device, agent = self.who(request), core.device_name(request.headers.get("User-Agent"))
        if device is None:
            self.show_code(agent)
            await ws.send_json({"t": "pair", "host": self.name})
            await ws.close()
            return ws
        try:
            hardware = self.make(agent)
        except OSError as e:
            print(f"remote: /dev/uinput: {e}", file=sys.stderr)
            await ws.send_json({"t": "error", "host": self.name, "text": "The TV is not ready"})
            await ws.close()
            return ws
        now = self.clock()
        if device not in self.open.values() and now - self.gone.get(device, -AWAY) >= AWAY:
            self.soon(self.tell(f"{agent} connected"))
        self.open[ws] = device
        hands = core.Hands()
        try:
            await ws.send_json({"t": "hello", "host": self.name, "full": FULL_PORT})
            async for m in ws:
                try:
                    message = json.loads(m.data)
                except (TypeError, ValueError):
                    continue
                if isinstance(message, dict) and message.get("t") == "ping":
                    await ws.send_json({"t": "pong"})
                else:
                    await hardware.write(hands.events(message))
        finally:
            await hardware.write(hands.release())
            hardware.close()
            del self.open[ws]
            self.gone[device] = self.clock()
        return ws

    # --- the menu's Remote page (X-Hostd-Status) ---

    async def status(self, _request):
        key, code = self.pairing.fresh(self.clock())
        url = f"http://{address()}:{PORT}"
        names = [self.pairing.devices[i]["name"] for i in dict.fromkeys(self.open.values()) if i in self.pairing.devices]
        rows = [{"title": n, "badge": "connected", "tone": "positive"} for n in names] or [{"title": "None connected"}]
        return web.json_response({"ok": True, "document": {
            "title": "Remote", "image": segno.make(f"{url}/#{key}", micro=False).svg_data_uri(scale=8, border=3, light="#ffffff"),
            "sections": [{"title": "Scan, or open on any phone or computer", "rows": [
                {"title": "Address", "value": url.removeprefix("http://")}, {"title": "Code", "value": code}]},
                {"title": "Devices", "rows": rows}]}})


async def serve(remote, port=PORT, status_port=STATUS_PORT):
    """Starts both servers; the runners, to stop them."""
    runners = []
    for app, host, p in ((remote.app(), None, port), (remote.status_app(), "127.0.0.1", status_port)):
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        await runner.setup()
        await web.TCPSite(runner, host, p).start()
        runners.append(runner)
    return runners


async def main():
    stop = asyncio.Event()  # as a container's first process it must say itself that it stops
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    runners = await serve(Remote(), PORT, STATUS_PORT)
    print(f"remote: http://{address()}:{PORT}", file=sys.stderr, flush=True)
    await stop.wait()
    for r in runners:
        await r.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
