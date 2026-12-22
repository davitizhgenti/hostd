"""The page in a real browser against the real server; only the input device
is a recorder. (make remote: never on the developer's own machine's uinput.)"""

import asyncio
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import server  # noqa: E402
from selenium import webdriver  # noqa: E402
from selenium.webdriver.chrome.service import Service  # noqa: E402
from selenium.webdriver.common.action_chains import ActionChains  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402

# By address, as a phone does: the browser gives a plain page less than it gives localhost.
URL, STATUS = f"http://{server.address()}:8890", "http://127.0.0.1:8891/status"
SIZES = {"phone": (390, 844, True), "small phone": (320, 568, True), "phone sideways": (844, 390, True),
         "tablet": (820, 1180, True), "computer": (1440, 900, False), "small window": (900, 600, False)}
F1, F2, SUPER, ESC = "\ue031", "\ue032", "\ue03d", "\ue00c"

# Every text that is drawn, and every button: overlaps, texts cut or off the screen, small targets.
GUARD = """
const seen = (e) => e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true});
const top = document.querySelector('dialog[open]') || document.body, W = innerWidth, H = innerHeight, bad = [], rects = [];
const walk = document.createTreeWalker(top, NodeFilter.SHOW_TEXT);
while (walk.nextNode()) {
  const n = walk.currentNode, p = n.parentElement;
  if (!n.data.trim() || !seen(p) || p.closest('script,style,svg') || (top === document.body && p.closest('dialog'))) continue;
  const range = document.createRange(); range.selectNodeContents(n);
  for (const drawn of range.getClientRects()) {
    if (drawn.width < 1) continue;
    const box = p.getBoundingClientRect(), cut = getComputedStyle(p).overflowX !== 'visible';  // ends with an ellipsis there
    const r = cut ? {left: drawn.left, right: Math.min(drawn.right, box.right), top: drawn.top, bottom: drawn.bottom} : drawn;
    if (r.left < 0 || r.right > W + .5 || r.top < 0 || r.bottom > H + .5) bad.push(`off the screen: ${n.data.trim()}`);
    rects.push([n.data.trim(), r]);
  }
}
rects.forEach(([a, r], i) => rects.slice(i + 1).forEach(([b, q]) => {
  if (Math.min(r.right, q.right) - Math.max(r.left, q.left) > 1
      && Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top) > 1 && a !== b)
    bad.push(`overlap: ${a} / ${b}`);
}));
for (const b of top.querySelectorAll('button')) {
  if (!seen(b) || (top === document.body && b.closest('dialog'))) continue;
  const r = b.getBoundingClientRect(), name = b.innerText || b.ariaLabel;
  if (r.width < 48 || r.height < 48) bad.push(`small: ${name} ${r.width}x${r.height}`);
  if (r.left < -.5 || r.right > W + .5 || r.top < -.5 || r.bottom > H + .5) bad.push(`button off the screen: ${name}`);
  if (b.scrollWidth > b.clientWidth + 1) bad.push(`cut: ${name}`);
}
return bad;
"""


class Recorder:
    """In place of server.Input: what the TV would get."""
    events, open = [], 0

    def __init__(self, _name):
        Recorder.open += 1

    async def write(self, events):
        Recorder.events += events

    def close(self):
        Recorder.open -= 1


def until(what, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if v := what():
            return v
        time.sleep(0.02)
    return what()


def took():
    """What arrived since the last call, once it is quiet."""
    until(lambda: Recorder.events, 1)
    time.sleep(0.12)
    out, Recorder.events = Recorder.events, []
    return out


def keys(events):
    return [(n, v) for k, n, v in events if k == "KEY"]


def status():
    return json.load(urllib.request.urlopen(STATUS))["document"]


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.told = []

        async def tell(summary, body="", seconds=8):
            cls.told.append((summary, body))
        cls.remote = server.Remote(make=Recorder, tell=tell, file=pathlib.Path(tempfile.mkdtemp()) / "devices.json")
        cls.loop = asyncio.new_event_loop()
        threading.Thread(target=cls.loop.run_forever, daemon=True).start()
        cls.runners = asyncio.run_coroutine_threadsafe(server.serve(cls.remote), cls.loop).result(5)

    def setUp(self):
        # A browser each: after many simulated touches one delivers no more.
        options = webdriver.ChromeOptions()
        for a in ("--headless=new", "--no-sandbox", "--ignore-certificate-errors", "--hide-scrollbars"):
            options.add_argument(a)
        self.d = webdriver.Chrome(options=options, service=Service("/usr/bin/chromedriver"))
        self.addCleanup(self.d.quit)
        self.remote.pairing.devices.clear()
        self.remote.pairing.wait, self.remote.pairing.until = 30, 0
        self.remote.pairing.renew(self.remote.clock())
        self.remote.asked = -60
        self.told.clear()

    # --- helpers ---

    def screen(self, name):
        w, h, touch = SIZES[name]
        self.d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                               {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": touch})
        self.d.execute_cdp_cmd("Emulation.setTouchEmulationEnabled", {"enabled": touch, "maxTouchPoints": 5 if touch else 1})

    def go(self, url=URL + "/"):
        self.d.get("about:blank")
        self.d.get(url)

    def state(self):
        return self.d.execute_script("return document.body.dataset.state")

    def connect(self, size):
        """Opens the page and connects with the QR code's key."""
        self.screen(size)
        self.go(f"{URL}/#{self.remote.pairing.key}")
        self.assertTrue(until(lambda: self.state() == "live"), "the QR code's key connects")
        took()

    def classes(self):
        return set(self.d.execute_script("return document.body.className").split())

    def touch(self, kind, *points):
        self.d.execute_cdp_cmd("Input.dispatchTouchEvent", {"type": "touch" + kind, "touchPoints": [
            {"x": x, "y": y, "id": i} for i, (x, y) in enumerate(points)]})

    def find(self, css):
        return self.d.find_element(By.CSS_SELECTOR, css)

    # --- how it looks ---

    def test_no_text_overlaps_and_every_target_is_big_enough(self):
        for size in SIZES:
            self.d.delete_all_cookies()
            self.remote.pairing.devices.clear()
            self.screen(size)
            self.go()
            self.assertTrue(until(lambda: self.state() == "pair"))
            self.assertEqual(self.d.execute_script(GUARD), [], f"{size}: pairing")
            self.connect(size)
            self.assertEqual(self.d.execute_script(GUARD), [], f"{size}: connected")
            self.d.execute_script("document.getElementById('more-open').click()")
            until(lambda: self.find("#devices").text)
            self.assertEqual(self.d.execute_script(GUARD), [], f"{size}: more keys")
            self.d.execute_script("document.getElementById('more').close()")
            if SIZES[size][2]:
                self.d.execute_script("document.getElementById('typing').click()")
                self.assertEqual(self.d.execute_script(GUARD), [], f"{size}: typing")
                self.d.execute_script("document.getElementById('numbering').click()")
                self.assertTrue(self.find("#numbers").is_displayed())
                self.assertEqual(self.d.execute_script(GUARD), [], f"{size}: number pad")
        said = [e["message"] for e in self.d.get_log("browser")]
        self.assertEqual([m for m in said if "favicon" not in m and "403" not in m], [])

    # --- connecting ---

    def test_a_new_device_needs_the_code_on_the_tv_and_is_then_known(self):
        self.screen("phone")
        self.go()
        self.assertTrue(until(lambda: self.state() == "pair"))
        self.assertTrue(until(lambda: self.told))
        code = self.told[0][0].split()[-1]
        self.assertEqual(code, status()["sections"][0]["rows"][1]["value"])
        self.find("#code").send_keys(f"{(int(code) + 1) % 10000:04}")
        self.assertTrue(until(lambda: "4 tries left" in self.find("#pair-note").text))
        self.find("#code").send_keys(code)
        self.assertTrue(until(lambda: self.state() == "live"))
        self.assertTrue(until(lambda: any("connected" in s for s, _ in self.told)))
        self.go()
        self.assertTrue(until(lambda: self.state() == "live"), "known: no code the second time")
        self.assertIn("connected", str(status()["sections"][1]))
        self.d.execute_script("document.getElementById('more-open').click()")
        until(lambda: self.find("#devices").text)
        self.find("#devices button").click()
        self.assertTrue(until(lambda: self.state() == "pair"), "forgotten: it needs the code again")

    def test_other_sites_and_unknown_devices_are_refused(self):
        def ask(path, method="GET", **headers):
            try:
                r = urllib.request.Request(URL + path, method=method, data=b"{}" if method == "POST" else None, headers=headers)
                return urllib.request.urlopen(r).status
            except urllib.error.HTTPError as e:
                return e.code
        self.assertEqual(ask("/"), 200)
        self.assertEqual(ask("/", Host="evil.example:8890"), 403)
        self.assertEqual(ask("/pair", "POST", Origin="http://evil.example"), 403)
        self.assertEqual(ask("/devices"), 403)
        self.assertEqual(ask("/devices/x", "DELETE"), 403)
        self.assertEqual(ask("/../server.py"), 404)

    # --- a phone ---

    def test_touch(self):
        self.connect("phone")
        self.touch("Start", (200, 300))
        self.touch("End")
        self.assertEqual(keys(took()), [("BTN_LEFT", 1), ("BTN_LEFT", 0)], "a tap clicks")
        time.sleep(0.4)
        self.touch("Start", (200, 300))
        for i in range(1, 11):
            self.touch("Move", (200 + 6 * i, 300))
        self.touch("End")
        got = took()
        self.assertEqual(keys(got), [], "a move does not click")
        self.assertGreater(sum(v for _, n, v in got if n == "REL_X"), 40)
        time.sleep(0.4)
        self.touch("Start", (150, 300), (250, 300))
        for i in range(1, 11):
            self.touch("Move", (150, 300 - 8 * i), (250, 300 - 8 * i))
        self.touch("End")
        got = took()
        self.assertEqual(keys(got), [])
        self.assertLess(sum(v for _, n, v in got if n == "REL_WHEEL_HI_RES"), -120, "fingers up: the page goes on")
        time.sleep(0.4)
        self.touch("Start", (150, 300), (250, 300))
        self.touch("End")
        self.assertEqual(keys(took()), [("BTN_RIGHT", 1), ("BTN_RIGHT", 0)], "two fingers: the right button")
        time.sleep(0.4)
        self.touch("Start", (200, 300))
        self.touch("End")
        self.touch("Start", (200, 300))
        for i in range(1, 6):
            self.touch("Move", (200 + 6 * i, 300))
        self.touch("End")
        self.assertEqual(keys(took()), [("BTN_LEFT", 1), ("BTN_LEFT", 0)] * 2, "tap, then hold and move: a drag")

    def test_a_lost_finger_does_not_stop_the_mouse(self):
        """The phone may never say that a finger left (a notification, another app)."""
        self.connect("phone")
        self.d.execute_script("""const pad = document.getElementById('pad');
            pad.setPointerCapture = () => {};  // a made-up finger cannot be captured
            pad.dispatchEvent(new PointerEvent('pointerdown',
                {pointerId: 77, isPrimary: true, clientX: 100, clientY: 200, bubbles: true, cancelable: true}));
            delete pad.setPointerCapture;""")
        time.sleep(0.4)
        self.touch("Start", (200, 300))
        for i in range(1, 11):
            self.touch("Move", (200 + 6 * i, 300))
        self.touch("End")
        got = took()
        self.assertGreater(sum(v for _, n, v in got if n == "REL_X"), 40, got)
        self.assertEqual([e for e in got if "WHEEL" in e[1]], [])

    def test_on_the_home_screen_it_has_its_icon(self):
        self.connect("phone")
        link = self.find("link[rel=manifest]").get_attribute("href")
        app = json.load(urllib.request.urlopen(link))
        self.assertEqual((app["display"], app["start_url"]), ("standalone", "/"))
        apple = self.find("link[rel=apple-touch-icon]").get_attribute("href").split("/")[-1]
        for path in [i["src"] for i in app["icons"]] + [apple]:
            size = self.d.execute_async_script("""const i = new Image(), done = arguments[1];
                i.onload = () => done(i.naturalWidth); i.onerror = () => done(0); i.src = arguments[0];""", path)
            self.assertGreaterEqual(size, 180, path)

    def test_moves_go_out_at_once_and_never_pile_up(self):
        self.connect("phone")
        sent = self.d.execute_script("""const out = [], real = socket; let waiting = 0;
            socket = {readyState: 1, get bufferedAmount() { return waiting; }, send: (s) => out.push(JSON.parse(s))};
            gather('move', 5, 0); const first = out.length;
            waiting = 100; for (let i = 0; i < 50; i++) gather('move', 1, 0);
            const during = out.length; waiting = 0;
            const end = performance.now() + 60; return [first, during];""")
        self.assertEqual(sent, [1, 1], "the first at once; while the network is behind, they are added up")

    def test_the_remotes_buttons_hold(self):
        self.connect("phone")
        r = self.find("#buttons [data-key=ArrowDown]").rect
        self.touch("Start", (r["x"] + 20, r["y"] + 20))
        self.assertEqual(keys(took()), [("KEY_DOWN", 1)], "down, and held: the TV repeats it")
        self.touch("End")
        self.assertEqual(keys(took()), [("KEY_DOWN", 0)])

    def test_the_number_pad(self):
        self.connect("phone")
        self.find("#numbering").click()
        self.assertFalse(self.find("#pad").is_displayed())
        for name, key in (("1", "KEY_1"), ("0", "KEY_0"), ("Ch +", "KEY_PAGEUP"), ("Ch −", "KEY_PAGEDOWN")):
            r = next(b for b in self.d.find_elements(By.CSS_SELECTOR, "#numbers .key") if b.text == name).rect
            self.touch("Start", (r["x"] + 20, r["y"] + 20))
            self.touch("End")
            self.assertEqual(keys(took()), [(key, 1), (key, 0)], name)
        for size in ("phone", "small phone", "phone sideways"):
            self.screen(size)
            if out := os.environ.get("OUT"):
                self.d.save_screenshot(f"{out}/remote-{size}.png")
        self.find("#typing").click()
        self.assertFalse(self.find("#numbers").is_displayed(), "typing has its own numbers")

    def test_typing_on_the_phones_keyboard(self):
        self.connect("phone")
        self.d.execute_script("document.getElementById('typing').click()")
        self.d.execute_cdp_cmd("Input.insertText", {"text": "Hi"})
        self.assertEqual([n for n, v in keys(took()) if v], ["KEY_LEFTSHIFT", "KEY_H", "KEY_I"])
        self.d.execute_cdp_cmd("Input.insertText", {"text": " გია"})
        self.assertEqual([e for e in took() if e[0] == "TEXT"], [("TEXT", "გია")])
        for n in range(1, 9):
            self.find("#text").send_keys("\ue003")
            self.assertEqual([k for k, v in keys(took()) if v], ["KEY_BACKSPACE"], f"delete {n}, past what was typed here too")
        self.find("#text").send_keys("\ue007")
        self.assertEqual([k for k, v in keys(took()) if v], ["KEY_ENTER"])

    # --- a computer ---

    def test_a_computers_mouse_and_keyboard(self):
        self.connect("computer")
        self.assertTrue(self.find("#full a").is_displayed(), "over HTTP: the way to the full keyboard is shown")
        self.find("#capture").click()
        self.assertTrue(until(lambda: "captured" in self.classes()))
        took()
        ActionChains(self.d).key_down("a").key_up("a").perform()
        self.assertEqual(keys(took()), [("KEY_A", 1), ("KEY_A", 0)])
        ActionChains(self.d).key_down(SUPER).key_up(SUPER).send_keys(F1).send_keys(F2).perform()
        self.assertEqual([n for n, v in keys(took()) if v], ["KEY_ESC", "KEY_LEFTMETA"],
                         "the Windows key opened this computer's menu, so it is not sent: F2 is")
        ActionChains(self.d).move_by_offset(30, 10).click().perform()
        self.assertEqual(keys(took()), [("BTN_LEFT", 1), ("BTN_LEFT", 0)])
        ActionChains(self.d).key_down("w").perform()
        self.d.execute_script("document.exitPointerLock()")
        self.assertEqual(keys(took()), [("KEY_W", 1), ("KEY_W", 0)], "leaving lets go of what was held")
        ActionChains(self.d).key_up("w").send_keys("a").perform()
        self.assertEqual(took(), [], "not captured: nothing is sent")

    def test_the_full_keyboard_over_https(self):
        caddyfile = pathlib.Path("/tmp/Caddyfile")
        caddyfile.write_text("{\n\tadmin off\n\tlocal_certs\n\tskip_install_trust\n\tauto_https disable_redirects\n}\n"
                             + (HERE.parent / "Caddyfile").read_text())
        caddy = subprocess.Popen(["caddy", "run", "--config", str(caddyfile), "--adapter", "caddyfile"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(caddy.wait)
        self.addCleanup(caddy.terminate)
        self.screen("computer")

        def live():
            try:
                self.go(f"https://127.0.0.1:8893/#{self.remote.pairing.key}")
            except Exception:  # noqa: BLE001 - Caddy is still starting
                return False
            return until(lambda: self.state() == "live", 1)
        self.assertTrue(until(live, 15), "the page works through Caddy, by address")
        self.assertFalse(self.find("#full").is_displayed())
        self.find("#capture").click()
        self.assertTrue(until(lambda: {"captured", "full"} <= self.classes()))
        self.assertTrue(self.d.execute_script("return Boolean(document.fullscreenElement)"))
        took()
        ActionChains(self.d).key_down(SUPER).key_up(SUPER).send_keys(F1).perform()
        self.assertEqual([n for n, v in keys(took()) if v], ["KEY_LEFTMETA", "KEY_F1"], "every key is the TV's")
        self.d.execute_script("document.exitFullscreen()")
        self.assertTrue(until(lambda: "captured" not in self.classes()))

    # --- going away ---

    def test_what_is_held_is_let_go_when_the_browser_vanishes(self):
        self.connect("phone")
        r = self.find("#buttons [data-key=ArrowDown]").rect
        self.touch("Start", (r["x"] + 20, r["y"] + 20))
        self.assertEqual(keys(took()), [("KEY_DOWN", 1)])
        self.go("about:blank")
        self.assertTrue(until(lambda: Recorder.events, 5))
        self.assertEqual(keys(took()), [("KEY_DOWN", 0)])
        self.assertTrue(until(lambda: Recorder.open == 0), "its input device is unplugged")

    def test_a_tv_that_is_not_ready_says_so(self):
        self.assertFalse(pathlib.Path("/dev/uinput").exists(), "never here: it would move this machine's mouse")
        self.remote.make = server.Input
        self.screen("phone")
        self.go(f"{URL}/#{self.remote.pairing.key}")
        self.assertTrue(until(lambda: "not ready" in self.find("#status").text), self.find("#status").text)
        self.remote.make = Recorder
        self.assertTrue(until(lambda: self.state() == "live"), "ready again: it connects by itself")

    def test_it_connects_again_by_itself(self):
        self.connect("phone")
        for ws in list(self.remote.open):
            asyncio.run_coroutine_threadsafe(ws.close(), self.loop).result(5)
        self.assertTrue(until(lambda: self.remote.open and self.state() == "live"))

    def test_every_button_of_the_remote(self):
        self.connect("phone")
        for name, key in (("Options", "KEY_COMPOSE"), ("Esc", "KEY_ESC"), ("Mute", "KEY_MUTE")):
            r = self.d.execute_script("""return [...document.querySelectorAll('#buttons .key')]
                .find(b => b.innerText === arguments[0]).getBoundingClientRect().toJSON()""", name)
            self.touch("Start", (r["x"] + 20, r["y"] + 20))
            self.touch("End")
            self.assertEqual(keys(took()), [(key, 1), (key, 0)], name)

    def test_it_stops_when_asked(self):
        code = "import asyncio, server; server.PORT, server.STATUS_PORT = 9990, 9991; asyncio.run(server.main())"
        p = subprocess.Popen([sys.executable, "-c", code], cwd=HERE.parent, stderr=subprocess.PIPE, text=True,
                             env={"REMOTE_DATA": tempfile.mkdtemp(), "PATH": "/usr/bin"})
        self.assertIn("9990", p.stderr.readline())
        began = time.monotonic()
        p.terminate()
        self.assertEqual(p.wait(5), 0)
        self.assertLess(time.monotonic() - began, 1.8, "Podman kills it after two seconds")


if __name__ == "__main__":
    unittest.main()
