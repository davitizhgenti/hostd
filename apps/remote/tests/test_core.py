"""What the page sends becomes input, and who may send it (core.py)."""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import core


class Input(unittest.TestCase):
    def setUp(self):
        self.hands = core.Hands()

    def test_keys_and_buttons(self):
        self.assertEqual(self.hands.events({"t": "key", "c": "KeyA", "d": 1}), [("KEY", "KEY_A", 1)])
        self.assertEqual(self.hands.events({"t": "key", "c": "KeyA", "d": 1}), [], "already down")
        self.assertEqual(self.hands.events({"t": "key", "c": "KeyA", "d": 0}), [("KEY", "KEY_A", 0)])
        self.assertEqual(self.hands.events({"t": "key", "c": "KeyA", "d": 0}), [], "already up")
        self.assertEqual(self.hands.events({"t": "btn", "b": "right", "d": 1}), [("KEY", "BTN_RIGHT", 1)])

    def test_nonsense_does_nothing(self):
        for m in (None, 5, [], {}, {"t": "key"}, {"t": "key", "c": "Power", "d": 1}, {"t": "key", "c": ["KeyA"], "d": 1},
                  {"t": "btn", "b": "x", "d": 1}, {"t": "move", "x": "1", "y": None}, {"t": "move", "x": 1.5}, {"t": "no"}):
            self.assertEqual(self.hands.events(m), [], m)

    def test_moves_are_bounded(self):
        self.assertEqual(self.hands.events({"t": "move", "x": 3, "y": -2}), [("REL", "REL_X", 3), ("REL", "REL_Y", -2)])
        self.assertEqual(self.hands.events({"t": "move", "x": 10**9, "y": 0}), [("REL", "REL_X", core.MAX_MOVE)])

    def test_scrolling_is_smooth_and_counts_notches(self):
        self.assertEqual(self.hands.events({"t": "wheel", "x": 0, "y": 80}), [("REL", "REL_WHEEL_HI_RES", -80)])
        self.assertEqual(self.hands.events({"t": "wheel", "x": 0, "y": 80}),
                         [("REL", "REL_WHEEL_HI_RES", -80), ("REL", "REL_WHEEL", -1)], "down on the page is down on the TV")

    def test_all_that_is_held_is_let_go(self):
        self.hands.events({"t": "key", "c": "ArrowUp", "d": 1})
        self.hands.events({"t": "btn", "b": "left", "d": 1})
        self.assertEqual(self.hands.release(), [("KEY", "BTN_LEFT", 0), ("KEY", "KEY_UP", 0)])
        self.assertEqual(self.hands.release(), [])

    def test_text(self):
        def typed(s):
            return self.hands.events({"t": "text", "s": s})
        self.assertEqual(typed("a"), [("KEY", "KEY_A", 1), ("KEY", "KEY_A", 0)])
        self.assertEqual(typed("?"), [("KEY", "KEY_LEFTSHIFT", 1), ("KEY", "KEY_SLASH", 1), ("KEY", "KEY_SLASH", 0),
                                      ("KEY", "KEY_LEFTSHIFT", 0)])
        self.assertEqual([e[1] for e in typed("a გამარჯობა!") if e[0] == "TEXT"], ["გამარჯობა"])
        self.assertEqual(typed("\x1b\x00"), [], "no control characters")
        self.assertEqual(len(typed("a" * 9999)), 2 * core.MAX_TEXT)
        self.assertEqual({c for c in map(chr, range(32, 127)) if c not in core.CHARS}, set(), "every ASCII character has its key")


class Pairs(unittest.TestCase):
    def setUp(self):
        self.p = core.Pairing(now=0)

    def wrong(self):
        return {"code": f"{(int(self.p.code) + 1) % 10000:04}"}

    def test_the_code_works_once(self):
        code = self.p.code
        token, _ = self.p.attempt({"code": code}, "iPhone", 1)
        self.assertEqual(self.p.devices[self.p.who(token)]["name"], "iPhone")
        self.assertNotIn(token, str(self.p.devices), "only its digest is kept")
        self.p.code = "0001" if code != "0001" else "0002"
        self.assertIsNone(self.p.attempt({"code": code}, "x", 2)[0])

    def test_the_qr_codes_key_works_once_and_for_five_minutes(self):
        key = self.p.key
        self.assertIsNone(self.p.attempt({"key": key}, "x", core.Pairing.LIVES + 1)[0])
        key = self.p.key
        self.assertTrue(self.p.attempt({"key": key}, "x", core.Pairing.LIVES + 2)[0])
        self.assertIsNone(self.p.attempt({"key": key}, "x", core.Pairing.LIVES + 3)[0])

    def test_five_wrong_codes_wait_longer_each_time(self):
        for wait, start in ((30, 100), (60, 200)):
            for _ in range(5):
                token, said = self.p.attempt(self.wrong(), "x", start)
                self.assertIsNone(token)
            self.assertIn(f"{wait} seconds", said)
            self.assertIsNone(self.p.attempt({"code": self.p.code}, "x", start + wait - 1)[0], "even the right one waits")
        self.assertTrue(self.p.attempt({"code": self.p.code}, "x", 261)[0])

    def test_nothing_is_no_code(self):
        for what in ({}, {"code": None}, {"code": ""}, {"key": ""}, {"key": None}):
            self.assertIsNone(core.Pairing(now=0).attempt(what, "x", 1)[0], what)

    def test_an_unknown_or_forgotten_token_is_nobody(self):
        self.assertIsNone(self.p.who(None))
        self.assertIsNone(self.p.who("x"))
        token, _ = self.p.attempt({"code": self.p.code}, "x", 1)
        self.p.devices.clear()
        self.assertIsNone(self.p.who(token))


class Requests(unittest.TestCase):
    def test_only_this_page_is_trusted(self):
        for host, origin, ok in (("192.168.1.30:8890", "http://192.168.1.30:8890", True), ("core.local:8890", None, True),
                                 ("core:8890", "http://core:8890", True), ("[fe80::1]:8890", "http://[fe80::1]:8890", True),
                                 ("192.168.1.30:8890", "https://evil.example", False), ("192.168.1.30:8890", "null", False),
                                 ("evil.example:8890", "http://evil.example:8890", False), ("", None, False), (None, None, False),
                                 ("[bad", None, False)):
            self.assertEqual(core.trusted(host, origin, "Core"), ok, (host, origin))

    def test_names(self):
        self.assertEqual(core.device_name("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Version/18 Safari/604"), "iPhone, Safari")
        self.assertEqual(core.device_name("Mozilla/5.0 (Linux; Android 15) Chrome/140 Mobile Safari/537"), "Android, Chrome")
        self.assertEqual(core.device_name("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Firefox/140.0"), "Linux, Firefox")
        self.assertEqual(core.device_name(""), "A device")


if __name__ == "__main__":
    unittest.main()
