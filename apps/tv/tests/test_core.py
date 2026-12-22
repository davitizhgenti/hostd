"""A remote's keys do what a television's do (core.py)."""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import core
from core import Channel, Tv

HERE = pathlib.Path(__file__).resolve().parent.parent
LISTED = [Channel(1, "Web", "https://w", True), Channel(2, "Two", "http://2"), Channel(4, "Four", "http://4"),
          *(Channel(20 + n, f"World {n}", f"http://w{n}") for n in range(12))]


class Watching(unittest.TestCase):
    def setUp(self):
        self.tv = Tv(LISTED, last=2)

    def press(self, *keys, now=10.0):
        return [self.tv.key(k, now) for k in keys][-1]

    def now_on(self):
        return self.tv.current.number

    def test_it_opens_on_the_last_channel_or_the_first_that_needs_no_page(self):
        self.assertEqual(self.now_on(), 2)
        self.assertEqual(Tv(LISTED, last=4).current.number, 4)
        self.assertEqual(Tv(LISTED, last=99).current.number, 2)

    def test_up_and_down_go_round(self):
        self.assertTrue(self.press("UP"))
        self.assertEqual(self.now_on(), 4)
        self.press("DOWN", "DOWN")
        self.assertEqual(self.now_on(), 1)
        self.press("DOWN")
        self.assertEqual(self.now_on(), 31)
        self.press("UP")
        self.assertEqual(self.now_on(), 1)

    def test_a_number_waits_for_its_next_digit(self):
        self.assertFalse(self.press("2"))
        self.assertEqual((self.tv.view(10).typed, self.now_on()), ("2", 2))
        self.assertFalse(self.tv.tick(11))
        self.tv.key("5", 11)
        self.assertFalse(self.tv.tick(12.4))
        self.assertTrue(self.tv.tick(12.5))
        self.assertEqual((self.now_on(), self.tv.typed), (25, ""))

    def test_ok_or_a_third_digit_ends_a_number_and_the_nearest_is_taken(self):
        self.assertTrue(self.press("4", "ENTER"))
        self.assertEqual(self.now_on(), 4)
        self.press("9", "9", "9")
        self.assertEqual(self.now_on(), 31)
        self.assertFalse(self.press("0", "ENTER"))

    def test_back_is_the_channel_before(self):
        self.assertFalse(self.press("ESC"), "none yet")
        self.press("UP", "ESC")
        self.assertEqual(self.now_on(), 2)
        self.press("BS")
        self.assertEqual(self.now_on(), 4)
        self.press("2", "ESC")
        self.assertEqual((self.now_on(), self.tv.typed), (4, ""), "a number begun is dropped first")

    def test_the_list(self):
        self.assertFalse(self.press("ENTER"))
        self.assertEqual([c.number for c, lit in self.tv.view(20).rows if lit], [2])
        self.assertEqual(self.now_on(), 2, "the picture stays while choosing")
        self.press("DOWN", "DOWN")
        self.assertTrue(self.press("ENTER"))
        self.assertEqual((self.now_on(), self.tv.view(20).rows), (20, []))
        self.press("ENTER", "DOWN")
        self.assertFalse(self.press("ESC"))
        self.assertEqual((self.now_on(), self.tv.cursor), (20, None))

    def test_the_lit_row_is_always_in_sight(self):
        self.press("ENTER")
        for key in ["DOWN"] * 20 + ["UP"] * 40:
            self.press(key)
            rows = self.tv.view(20).rows
            self.assertEqual((len(rows), sum(lit for _, lit in rows)), (9, 1))

    def test_a_browsers_keys_do_the_same(self):
        self.press("ArrowUp", "BrowserBack")
        self.assertEqual(self.now_on(), 2)
        self.press("Digit4", "Enter")
        self.assertEqual(self.now_on(), 4)
        self.assertFalse(self.press("KeyQ"))

    def test_the_banner_and_a_channel_that_does_not_answer(self):
        self.press("UP", now=10)
        self.assertEqual((self.tv.view(17).banner, self.tv.view(17).lost), (True, False), "until there is a picture")
        self.assertTrue(self.tv.view(19).lost)
        self.tv.started(20)
        self.assertEqual((self.tv.view(22).banner, self.tv.view(22).lost), (True, False))
        self.assertFalse(self.tv.view(24).banner)
        self.tv.ended()
        self.assertTrue(self.tv.view(30).lost, "it stopped")
        self.tv.started(31)
        self.press("TAB", now=50)
        self.assertTrue(self.tv.view(51).banner)


class Files(unittest.TestCase):
    def test_the_shipped_channels(self):
        listed, playlist = core.channels((HERE / "channels.toml").read_text())
        names = {c.name: c for c in listed}
        self.assertEqual([names[n].number for n in ("Rustavi 2", "Imedi", "TV Pirveli")], [1, 2, 3])
        self.assertTrue(names["Rustavi 2"].web and not names["Imedi"].web)
        self.assertEqual(playlist, "")
        self.assertEqual((HERE / "channels.toml").read_text().count("\nsource = "), len(listed), "each names its official page")

    def test_a_broken_file_says_why(self):
        for text, why in (("[[channel", "channels.toml"), ('[[channel]]\nnumber = 1\nname = "x"', "stream or web"),
                          ('[[channel]]\nnumber = 1\nname = "x"\nstream = "file:///etc/passwd"', "address"),
                          ('[[channel]]\nnumber = 1\nname = "a"\nstream = "http://a"\n' * 2, "two channels")):
            with self.assertRaises(core.Problem) as e:
                core.channels(text)
            self.assertIn(why, str(e.exception))
        with self.assertRaises(core.Problem):
            Tv([])

    def test_a_playlist(self):
        got = core.playlist('#EXTM3U\n#EXTINF:-1 tvg-id="a,b" group-title="News",One, two\nhttp://one\n\n'
                            "#EXTINF:-1,Bad\nrtmp://no\nhttps://three\n")
        self.assertEqual([(c.number, c.name, c.url) for c in got], [(100, "One, two", "http://one"), (101, "Bad", "https://three")])


class Unit(unittest.TestCase):
    def test_what_chromium_leaves_behind_is_cleaned_up(self):
        """Each page left stayed as a dozen dead processes: Python is no init."""
        unit = (pathlib.Path(__file__).resolve().parent.parent / "tv.container").read_text()
        self.assertIn("\nRunInit=true\n", unit)



if __name__ == "__main__":
    unittest.main()
