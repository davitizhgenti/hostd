import unittest

from hostd_shell.core import status

APPS = [{"id": "jellyfin", "name": "Jellyfin", "surface": "background"},
        {"id": "samba", "name": "Samba", "surface": "background"},
        {"id": "nextcloud", "name": "Nextcloud", "surface": "background"},
        {"id": "dolphin", "name": "Dolphin", "surface": "window"}]


class Services(unittest.TestCase):
    def test_up_starting_and_failed_services_have_a_square_and_a_stopped_one_none(self):
        instances = [{"app": "jellyfin", "state": "running"}, {"app": "nextcloud", "state": "starting"},
                     {"app": "samba", "state": "failed"}, {"app": "dolphin", "state": "running"}]
        got = status.services(instances, APPS)
        self.assertEqual([(s["id"], s["state"], s["tone"]) for s in got],
                         [("samba", "failed", "danger"), ("jellyfin", "running", "positive"),
                          ("nextcloud", "starting", "warning")])
        self.assertEqual(status.services([{"app": "jellyfin", "state": "stopped"}], APPS), [])

    def test_a_line_that_overflows_gives_its_last_place_to_the_count(self):
        self.assertEqual(status.capped(range(6)), (list(range(6)), 0))
        self.assertEqual(status.capped(range(7)), (list(range(5)), 2))
        self.assertEqual(status.capped(range(40)), (list(range(5)), 35))
        self.assertEqual(status.capped([]), ([], 0))


CABLE = {"link": "cable", "internet": True}
WIFI = {"link": "wifi", "internet": True}


class Connection(unittest.TestCase):
    def test_the_sign_by_the_clock(self):
        def sign(link, internet):
            c = status.connection({"link": link, "internet": internet})
            return (c["icon"], c["text"], c["off"]) if c else None
        self.assertEqual(sign("cable", True), ("ethernet-port", "Cable", False))
        self.assertEqual(sign("wifi", True), ("wifi", "Wi-Fi", False))
        self.assertEqual(sign("wifi", False), ("wifi", "No internet", True))
        self.assertEqual(sign("none", False), ("unplug", "Not connected", True))
        self.assertEqual(sign("wifi", None), ("wifi", "Wi-Fi", False), "not asked yet: no alarm")
        self.assertIsNone(sign("none", None))
        self.assertEqual(status.connection(None), {}, "an older hostd")

    def test_a_notice_when_the_internet_goes_and_when_it_is_back(self):
        lost = {"link": "wifi", "internet": False}
        unplugged = {"link": "none", "internet": False}
        self.assertEqual(status.connection_notice(WIFI, lost), ("No internet", "Wi-Fi is connected, but nothing answers"))
        self.assertEqual(status.connection_notice(CABLE, unplugged), ("No internet", "No cable and no Wi-Fi is connected"))
        self.assertEqual(status.connection_notice(unplugged, CABLE), ("Internet is back", "Connected by Cable"))

    def test_nothing_is_said_when_nothing_was_lost(self):
        self.assertIsNone(status.connection_notice({}, WIFI), "the first answer is no news")
        self.assertIsNone(status.connection_notice({}, {"link": "none", "internet": False}))
        self.assertIsNone(status.connection_notice(WIFI, CABLE), "a cable plugged in: the sign says so")
        self.assertIsNone(status.connection_notice(WIFI, {}), "hostd stopped answering, not the internet")


if __name__ == "__main__":
    unittest.main()
