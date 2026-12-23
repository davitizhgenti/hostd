"""The mouse's pointer, hints and the focus panel with no Qt."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # the shell
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from test_nav import go, make, to_row  # noqa: E402

from hostd_shell import input as inp  # noqa: E402
from hostd_shell.core import hints, nav, pointers  # noqa: E402


class Mouse(unittest.TestCase):
    def test_the_first_sample_after_opening_and_tiny_moves_are_not_the_mouse_moving(self):
        m = pointers.Mouse()
        self.assertFalse(m.moved(100, 100, 1920, 1080, 0.0, 0.0)[0])  # where it already was
        self.assertFalse(m.moved(101, 100, 1920, 1080, 0.1, 0.0)[0])  # a hover, no movement
        changed, wait = m.moved(400, 300, 1920, 1080, 0.2, 0.0)
        self.assertTrue(changed and wait is None)
        self.assertAlmostEqual(m.state["x"], 400 / 1920)
        self.assertAlmostEqual(m.state["y"], 300 / 1080)
        self.assertTrue(m.state["visible"])
        m.reset()
        self.assertFalse(m.moved(900, 900, 1920, 1080, 0.3, 0.0)[0])  # the menu opened again

    def test_a_gaming_mouse_is_applied_at_most_every_few_milliseconds(self):
        m, t = pointers.Mouse(), 100.0  # the clock is long past the first move
        m.moved(0, 0, 1920, 1080, t, 0.008)
        changed, wait = m.moved(50, 50, 1920, 1080, t + 0.001, 0.008)
        self.assertTrue(changed)
        self.assertIsNone(wait)  # applied at once: nothing was applied before it
        changed, wait = m.moved(60, 60, 1920, 1080, t + 0.002, 0.008)
        self.assertFalse(changed)
        self.assertAlmostEqual(wait, 0.007, places=3)  # waits for its turn
        m.moved(70, 70, 1920, 1080, t + 0.003, 0.008)  # a newer move replaces the waiting one
        self.assertTrue(m.apply(t + 0.009))
        self.assertAlmostEqual(m.state["x"], 70 / 1920)
        self.assertFalse(m.apply(t + 0.010))  # nothing waits

    def test_a_window_with_no_size_is_ignored(self):
        self.assertFalse(pointers.Mouse().moved(1, 1, 0, 1080, 0.0, 0.0)[0])

    def test_hover_shows_only_while_the_pointer_does(self):
        m = pointers.Mouse()
        self.assertTrue(m.hover(3))
        self.assertFalse(m.hover(3), "no change, nothing to tell")
        self.assertEqual(m.hovers(), [], "not visible yet")
        m.moved(0, 0, 100, 100, 0.0, 0.0)
        m.moved(50, 50, 100, 100, 1.0, 0.0)
        self.assertEqual(m.hovers(), [{"row": 3, "colour": ""}])
        self.assertTrue(m.down(True) and m.state["down"])
        self.assertTrue(m.hide())
        self.assertEqual((m.state["visible"], m.state["down"], m.hovers()), (False, False, []))


class Hints(unittest.TestCase):
    def buttons(self, n):
        return [h["what"] for h in hints.hints(n)]

    def test_hints_follow_the_overlay(self):
        n, d = make()
        go(n, d, inp.RIGHT, inp.RIGHT)
        row = next(r for r in n.page_rows() if r.confirm)
        to_row(n, d, row.title)
        self.assertIn("choose", self.buttons(n))
        go(n, d, inp.ACTIVATE)
        self.assertEqual(self.buttons(n), ["answer", "choose", "cancel"])
        go(n, d, inp.BACK)
        n.overlay = nav.Options(next(r for r in n.all_rows["apps"] if r.sheet))
        self.assertEqual(self.buttons(n), ["move", "choose", "close"])

    def test_back_is_offered_only_where_there_is_a_back(self):
        n, _ = make()
        self.assertNotIn("back", self.buttons(n))
        n.set_filter("jelly")
        self.assertIn("back", self.buttons(n))

    def test_the_hints_name_keys(self):
        n, _ = make()
        self.assertTrue(all(h["button"] in inp.KEYS.values() for h in hints.hints(n)))


class FocusInfo(unittest.TestCase):
    def test_nothing_current_is_nothing_to_show(self):
        self.assertEqual(hints.focus_info(None), {})

    def test_the_current_row_as_the_tiles_panel_shows_it(self):
        n, _ = make()
        info = hints.focus_info(n.current_row())
        self.assertEqual(info["title"], n.current_row().title)
        self.assertEqual(set(info), {"title", "subtitle", "badge", "tone", "mark", "launcher", "banner", "details", "picture"})


if __name__ == "__main__":
    unittest.main()
