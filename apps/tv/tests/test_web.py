"""The page's driver against a Chromium that is slow to start: what it is told, and in which order."""

import asyncio
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import web


class Slow:
    """Chromium's DevTools, still busy: it answers nothing by itself."""
    closed = False

    def __init__(self):
        self.told = []

    async def send_json(self, message):
        self.told.append(message)


class Starting(unittest.IsolatedAsyncioTestCase):
    async def test_no_page_opens_before_chromium_has_the_script_that_fills_the_screen(self):
        w = web.Web("", print, print)
        w.socket = Slow()
        w.set_up()
        w.open("https://example.org/tv")
        await asyncio.sleep(0)
        opened = [m["params"]["url"] for m in w.socket.told if m["method"] == "Page.navigate"]
        self.assertEqual(opened, [], "it would show its header and its notices")
        script = next(m["id"] for m in w.socket.told if m["method"] == "Page.addScriptToEvaluateOnNewDocument")
        w.heard({"id": script, "result": {"identifier": "1"}})
        await asyncio.sleep(0)
        opened = [m["params"]["url"] for m in w.socket.told if m["method"] == "Page.navigate"]
        self.assertEqual(opened, ["https://example.org/tv"])
        w.open("")
        await asyncio.sleep(0)
        self.assertEqual(w.socket.told[-1]["params"]["url"], web.EMPTY)
