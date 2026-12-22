"""A controller's events become the menu's verbs (core/pad.py)."""

import unittest

from hostd_shell import input as inp
from hostd_shell.core import pad


class Buttons(unittest.TestCase):
    def test_each_button_on_press_only(self):
        p = pad.Pad()
        for code, verb in ((pad.BTN_SOUTH, inp.ACTIVATE), (pad.BTN_EAST, inp.BACK), (pad.BTN_NORTH, inp.ACTIONS),
                           (pad.BTN_WEST, inp.ACTIONS), (pad.BTN_START, inp.ACTIONS), (pad.BTN_TR, inp.NEXT_TAB)):
            self.assertEqual(p.button(code, True, 0), [verb])
            self.assertEqual(p.button(code, False, 0), [])

    def test_a_held_button_does_not_repeat(self):
        p = pad.Pad()
        p.button(pad.BTN_SOUTH, True, 0)
        self.assertEqual((p.tick(5), p.next_due()), ([], None))

    def test_unknown_codes_do_nothing(self):
        self.assertEqual(pad.Pad().button(0x2C0, True, 0), [])
        self.assertEqual(pad.Pad().axis(0x28, 1, 0), [])


class Guide(unittest.TestCase):
    """Guide is the apps' on a tap (Steam's overlay); held a second, it is the menu's."""

    def test_a_tap_does_nothing(self):
        p = pad.Pad()
        self.assertEqual(p.button(pad.BTN_MODE, True, 0), [])
        self.assertEqual(p.button(pad.BTN_MODE, False, pad.HOLD / 2), [])
        self.assertEqual((p.tick(5), p.next_due()), ([], None))

    def test_held_a_second_it_opens_the_menu_once(self):
        p = pad.Pad()
        p.button(pad.BTN_MODE, True, 10)
        self.assertEqual(p.next_due(), 10 + pad.HOLD)
        self.assertEqual(p.tick(10 + pad.HOLD / 2), [])
        self.assertEqual(p.tick(10 + pad.HOLD), [pad.GUIDE])
        self.assertEqual(p.tick(10 + pad.HOLD * 3), [], "once per hold")
        self.assertIsNone(p.next_due())
        self.assertEqual(p.button(pad.BTN_MODE, False, 13), [])

    def test_a_held_direction_and_guide_together(self):
        p = pad.Pad()
        p.button(pad.BTN_MODE, True, 0)
        p.button(pad.BTN_DPAD_DOWN, True, 0)
        self.assertEqual(sorted(p.tick(pad.HOLD)), sorted([pad.GUIDE, inp.DOWN]))


class Directions(unittest.TestCase):
    def test_a_held_direction_repeats_then_stops_on_release(self):
        p = pad.Pad()
        self.assertEqual(p.button(pad.BTN_DPAD_DOWN, True, 10), [inp.DOWN])
        self.assertEqual(p.tick(10 + pad.FIRST / 2), [])
        self.assertEqual(p.tick(10 + pad.FIRST), [inp.DOWN])
        self.assertAlmostEqual(p.next_due(), 10 + pad.FIRST + pad.EVERY)
        self.assertEqual(p.tick(10 + pad.FIRST + pad.EVERY), [inp.DOWN])
        p.button(pad.BTN_DPAD_DOWN, False, 11)
        self.assertEqual((p.tick(20), p.next_due()), ([], None))

    def test_a_late_tick_gives_one_repeat_not_a_burst(self):
        p = pad.Pad()
        p.button(pad.BTN_DPAD_DOWN, True, 0)
        self.assertEqual(p.tick(30), [inp.DOWN])
        self.assertEqual(p.tick(30), [])

    def test_the_hat(self):
        p = pad.Pad()
        self.assertEqual(p.axis(pad.ABS_HAT0Y, -1, 0), [inp.UP])
        self.assertEqual(p.axis(pad.ABS_HAT0Y, 0, 0), [])
        self.assertEqual(p.axis(pad.ABS_HAT0Y, 1, 0), [inp.DOWN])
        self.assertIsNotNone(p.next_due())
        p.axis(pad.ABS_HAT0Y, 0, 0)
        self.assertIsNone(p.next_due())

    def test_a_stick_has_a_gap_so_it_does_not_flicker(self):
        p = pad.Pad()
        self.assertEqual(p.axis(pad.ABS_Y, 0.5, 0), [])  # not far enough
        self.assertEqual(p.axis(pad.ABS_Y, 0.7, 0), [inp.DOWN])
        self.assertEqual(p.axis(pad.ABS_Y, 0.5, 0), [])  # still held: under ON, over OFF
        self.assertEqual(p.axis(pad.ABS_Y, 0.7, 0), [])  # so no second press
        self.assertEqual(p.axis(pad.ABS_Y, 0.3, 0), [])  # let go
        self.assertIsNone(p.next_due())
        self.assertEqual(p.axis(pad.ABS_Y, 0.7, 0), [inp.DOWN])

    def test_a_stick_swung_across_lets_go_then_presses_the_other_way(self):
        p = pad.Pad()
        p.axis(pad.ABS_X, -0.9, 0)
        self.assertEqual(p.axis(pad.ABS_X, 0.9, 0), [inp.RIGHT])
        self.assertEqual(p.tick(pad.FIRST), [inp.RIGHT])

    def test_two_sources_of_one_direction_hold_it_until_both_let_go(self):
        p = pad.Pad()
        p.button(pad.BTN_DPAD_DOWN, True, 0)
        self.assertEqual(p.axis(pad.ABS_Y, 0.9, 0), [])
        p.button(pad.BTN_DPAD_DOWN, False, 0)
        self.assertIsNotNone(p.next_due())
        p.axis(pad.ABS_Y, 0, 0)
        self.assertIsNone(p.next_due())

    def test_the_right_stick_and_the_triggers(self):
        p = pad.Pad()
        self.assertEqual(p.axis(pad.ABS_RX, 1, 0), [inp.NEXT_TAB])
        self.assertEqual(p.axis(pad.ABS_RZ, 0.8, 0), [inp.PAGE_DOWN])
        self.assertEqual(p.axis(pad.ABS_RZ, -1, 0), [])  # a trigger has no low end


class Normalize(unittest.TestCase):
    def test_sticks_and_triggers(self):
        self.assertEqual(pad.normalize(pad.ABS_X, -32768, -32768, 32767), -1)
        self.assertAlmostEqual(pad.normalize(pad.ABS_X, 128, 0, 255), 0.0039, places=3)
        self.assertEqual(pad.normalize(pad.ABS_RZ, 255, 0, 255), 1)
        self.assertEqual(pad.normalize(pad.ABS_RZ, 0, 0, 1023), 0)
        self.assertEqual(pad.normalize(pad.ABS_X, 5, 0, 0), 0)  # a broken range


if __name__ == "__main__":
    unittest.main()
