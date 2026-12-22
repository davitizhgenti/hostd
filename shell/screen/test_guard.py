"""The look's guardrail on the screen: in every state the golden images
show, at every size, no text runs into another, and none leaves the screen.

Text is measured where it is drawn (its own width, not its box's), cut by
whatever clips it; text under an open panel or question is behind the dim
and does not count. Long names must fit by being cut (Txt elides), never by
overlapping."""

import copy
import unittest

from PySide6.QtCore import QRectF
from test_golden import STATES, drive, opened

import fixtures
from harness import Screen

SIZES = {"1280x800": (1280, 800), "1920x1080": (1920, 1080), "3840x2160": (3840, 2160)}
OVERLAYS = ("panel", "band")  # over the dimmed menu: what is under them does not count
TOL = 0.5


def texts(s):
    """(name, rect) of each Txt drawn: visible, not see-through, inside its clips."""
    out = []

    def walk(item, clip, overlay):
        name = item.objectName()
        if name in OVERLAYS:
            overlay = name
        if item.clip():
            r = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
            clip = clip.intersected(r)
        # A Txt is known by its alignH (no metaObject(): PySide keeps those wrappers
        # by address, and a later item at the same address would come back as one).
        if item.property("alignH") is not None and item.property("text") and s.shown(item):
            r = drawn(item).intersected(clip)
            if r.width() > TOL and r.height() > TOL:
                out.append((name or item.property("text"), r, overlay))
        for child in item.childItems():
            if child.isVisible():
                walk(child, clip, overlay)

    walk(s.window.contentItem(), QRectF(-1e6, -1e6, 2e6, 2e6), None)
    return out


def drawn(item):
    """Where its letters are: its painted width, placed by its alignment."""
    w, h = item.width(), item.height()
    cw, ch = min(w, item.property("contentWidth")), min(h, item.property("contentHeight"))
    align, valign = item.property("alignH"), item.property("alignV")
    x = w - cw if align & 2 else (w - cw) / 2 if align & 4 else 0
    y = h - ch if valign & 64 else (h - ch) / 2 if valign & 128 else 0
    return item.mapRectToScene(QRectF(x, y, cw, ch))


def check(test, s, where):
    found = texts(s)
    if any(o for _, _, o in found):  # an overlay is open: the menu under it is dimmed and covered
        found = [t for t in found if t[2] or t[0] in ("hints", "message") or "hint" in str(t[0]).lower()]
    w, h = s.size
    screen = QRectF(0, 0, w, h)
    for name, r, _ in found:
        test.assertTrue(screen.adjusted(-TOL, -TOL, TOL, TOL).contains(r), f"{where}: {name!r} leaves the screen: {r}")
    for i, (a, ra, _) in enumerate(found):
        for b, rb, _ in found[i + 1:]:
            both = ra.intersected(rb)
            test.assertFalse(both.width() > TOL and both.height() > TOL,
                             f"{where}: {a!r} {ra.getRect()} runs into {b!r} {rb.getRect()}")


class NoTextOverlaps(unittest.TestCase):
    def test_every_state_at_every_size(self):
        for size_name, size in SIZES.items():
            for state, surface, steps, _ in STATES:
                if surface == "Gallery":
                    continue  # the component sheet: every state side by side on purpose
                with self.subTest(size=size_name, state=state), opened(size, surface) as s:
                    drive(s, steps)
                    check(self, s, f"{size_name} {state}")

    def test_long_names_are_cut_not_overlapped(self):
        reads = copy.deepcopy(fixtures.READS)
        for a in reads["/v1/apps"]:
            a["spec"]["name"] = a["spec"]["name"] + " with a much longer name than any screen has room for"
        for size_name, size in SIZES.items():
            with self.subTest(size=size_name), Screen(size, reads=reads) as s:
                s.verb("down")
                check(self, s, f"{size_name} long names")
                s.verb("actions")
                check(self, s, f"{size_name} long names, options")


class TheGuardWorks(unittest.TestCase):
    def test_it_sees_the_texts_and_catches_one_on_another(self):
        with Screen((1920, 1080)) as s:
            self.assertGreater(len(texts(s)), 8, "it measures the screen's texts")
            s.shell.menu.say("Cannot reach hostd: " + "the socket did not answer, " * 8, error=True)
            s.settle()
            check(self, s, "a long message, cut")
            s.item("message").setProperty("width", s.size[0])  # its limit gone: it runs into the hints
            s.settle()
            with self.assertRaises(AssertionError):
                check(self, s, "a message with no limit")

    def test_a_long_message_stops_before_the_hints(self):
        with Screen((1920, 1080)) as s:
            s.shell.menu.say("Cannot reach hostd: " + "the socket did not answer, " * 8, error=True)
            s.settle()
            check(self, s, "a long message")

if __name__ == "__main__":
    unittest.main()
