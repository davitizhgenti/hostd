"""Tests of hostd-shell's parts that need no screen: run with
python3 -m unittest discover -s shell/tests."""

import datetime
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # the shell
sys.path.insert(0, ROOT)

from hostd_shell import background, menufile, notices, views  # noqa: E402
from hostd_shell import input as inp  # noqa: E402


def tokens():
    with open(os.path.join(ROOT, "tokens.json")) as f:
        return json.load(f)

INSTANCES = [
    {"id": "steam", "app": "steam", "name": "Steam", "surface": "window", "state": "running"},
    {"id": "hostd-menu", "app": "hostd-menu", "surface": "window", "state": "running"},
    {"id": "job", "app": "job", "surface": "none", "state": "running"},
    {"id": "old", "app": "old", "surface": "window", "state": "exited"},
]
APPS = [
    {"id": "steam", "name": "Steam", "surface": "window", "actions": [{"id": "bigpicture", "name": "Big Picture"}]},
    {"id": "steam-570", "name": "Dota 2", "surface": "window", "under": "steam"},
    {"id": "chromium", "name": "Chromium", "surface": "window"},
    {"id": "hostd-menu", "name": "Menu", "surface": "window"},
    {"id": "job", "surface": "none"},
]


class AppsPage(unittest.TestCase):
    def setUp(self):
        self.rows, self.summary = views.apps_page(INSTANCES, APPS)

    def titles(self, rows):
        return [r.title for r in rows]

    def test_one_row_per_app_running_first(self):
        # No list of running apps apart: a running app is marked in place.
        self.assertEqual(self.titles(views.visible(self.rows, "")), ["Steam", "Chromium"])
        self.assertEqual([r.kind for r in self.rows], [views.ITEM] * len(self.rows))
        self.assertEqual(self.summary, "1 running   2 apps")

    def test_running_row(self):
        r = self.rows[0]
        self.assertEqual((r.instance, r.mark, r.badge, r.subtitle), ("steam", "positive", "", ""))
        self.assertEqual(r.call, views.Call("POST", "/v1/instances/steam/switch", leaves=True))
        self.assertEqual(self.titles(r.sheet), ["Bring to front", "Close", "Big Picture", "Dota 2"])
        self.assertEqual(r.sheet[1].tone, "danger")

    def test_several_instances_each_in_the_options(self):
        two = INSTANCES + [{"id": "steam#2", "app": "steam", "surface": "window", "state": "starting"}]
        rows, _ = views.apps_page(two, APPS)
        self.assertEqual(self.titles(rows[0].sheet)[:4],
                         ["Bring to front  steam", "Close  steam", "Bring to front  steam#2", "Close  steam#2"])

    def test_nested_apps_only_when_filtering(self):
        dota = [r for r in self.rows if r.app == "steam-570"]
        self.assertTrue(dota and dota[0].under and dota[0].value == "Steam")
        self.assertEqual(self.titles(views.visible(self.rows, "dota")), ["Dota 2"])
        self.assertEqual(self.titles(views.visible(self.rows, "  ")), self.titles(views.visible(self.rows, "")))

    def test_a_running_nested_app_is_next_to_its_launcher(self):
        dota = {"id": "steam-570", "app": "steam-570", "name": "Dota 2", "surface": "window", "state": "running"}
        rows, summary = views.apps_page(INSTANCES + [dota], APPS)
        self.assertEqual(self.titles(views.visible(rows, "")), ["Steam", "Dota 2", "Chromium"])
        self.assertEqual(summary, "2 running   2 apps")

    def test_app_row_and_its_sheet(self):
        rows, summary = views.apps_page([], APPS)
        steam = rows[0]
        self.assertEqual((steam.title, steam.value, steam.mark, steam.instance), ("Steam", "", "", ""))
        self.assertEqual(steam.call, views.Call("POST", "/v1/apps/steam/open", leaves=True))
        self.assertEqual(self.titles(steam.sheet), ["Start", "Big Picture", "Dota 2"])
        self.assertEqual(steam.sheet[1].call, views.Call("POST", "/v1/apps/steam/open", {"action": "bigpicture"}, leaves=True))
        self.assertEqual(summary, "2 apps")

    def test_instances_of_no_app_are_listed(self):
        run = {"id": "run-1", "app": "run-1", "name": "make", "surface": "window", "state": "running"}
        rows, _ = views.apps_page(INSTANCES + [run], APPS)
        self.assertEqual((rows[0].title, rows[0].instance, rows[0].mark), ("make", "run-1", "positive"))

    def test_key_keeps_identity(self):
        again, _ = views.apps_page(INSTANCES, APPS)
        self.assertEqual([r.key() for r in again], [r.key() for r in self.rows])


FOLDER_APPS = APPS + [
    {"id": "dolphin", "name": "Dolphin", "surface": "window", "folder": "Games/Dolphin"},
    {"id": "mkw", "name": "Mario Kart Wii", "surface": "window", "folder": "Games/Dolphin/Wii"},
    {"id": "smg", "name": "Super Mario Galaxy", "surface": "window", "folder": "Games/Dolphin/Wii"},
    {"id": "steam-folder", "name": "Steam", "surface": "window", "folder": "Games/Steam"},
]


class Folders(unittest.TestCase):
    def titles(self, path=(), apps=FOLDER_APPS, root=(), tabs=()):
        rows, _ = views.apps_page(INSTANCES, apps, path, root, tabs)
        return [(r.kind, r.title) for r in views.visible(rows, "")]

    def test_running_then_folders_then_apps(self):
        self.assertEqual(self.titles(), [("item", "Steam"), ("folder", "Games"), ("item", "Chromium")])

    def test_opening_a_folder(self):
        self.assertEqual(self.titles(("Games",)), [("folder", "Dolphin"), ("folder", "Steam")])
        self.assertEqual(self.titles(("Games", "Dolphin")), [("folder", "Wii"), ("item", "Dolphin")])
        self.assertEqual(self.titles(("Games", "Dolphin", "Wii")),
                         [("item", "Mario Kart Wii"), ("item", "Super Mario Galaxy")])

    def test_folder_row(self):
        rows, _ = views.apps_page(INSTANCES, FOLDER_APPS)
        games = next(r for r in rows if r.kind == views.FOLDER)
        self.assertEqual((games.value, games.icon, games.call), ("4 apps", "folder", views.local("folder", ["Games"])))

    def test_games_under_steam_are_in_its_folder_too(self):
        dota = {"id": "steam-570", "name": "Dota 2", "surface": "window", "under": "steam", "folder": "Games/Steam"}
        apps = FOLDER_APPS + [dota]
        rows, _ = views.apps_page(INSTANCES, apps, ("Games", "Steam"))
        self.assertEqual([r.title for r in views.visible(rows, "")], ["Steam", "Dota 2"])
        steam = next(r for r in rows if r.app == "steam")
        self.assertIn("Dota 2", [x.title for x in steam.sheet])  # and still in Steam's options

    def test_filtering_searches_every_folder(self):
        rows, _ = views.apps_page(INSTANCES, FOLDER_APPS)
        self.assertEqual([r.title for r in views.visible(rows, "mario")], ["Mario Kart Wii", "Super Mario Galaxy"])
        self.assertEqual(next(r for r in rows if r.app == "mkw").value, "Games / Dolphin / Wii")
        self.assertTrue(all(r.kind != views.FOLDER for r in views.visible(rows, "a")))


class Tabs(unittest.TestCase):
    def test_categories(self):
        cats = views.categories([menufile.Tab("Games", "gamepad-2", "tiles"), menufile.Tab("Services", "server")])
        self.assertEqual([c.name for c in cats], ["Apps", "Games", "Services", "Settings", "Status"])
        self.assertEqual([c.key for c in cats][:3], ["apps", "tab:Games", "tab:Services"])
        self.assertEqual((cats[1].kind, cats[1].root, cats[1].icon, cats[1].view), ("apps", ("Games",), "gamepad-2", "tiles"))
        self.assertEqual((cats[2].view, cats[0].view), ("list", "list"))

    def test_services_is_a_tab_with_or_without_the_file(self):
        self.assertEqual([c.name for c in views.categories()], ["Apps", "Services", "Settings", "Status"])
        cats = views.categories([menufile.Tab("Games", "gamepad-2")])
        self.assertEqual([c.name for c in cats], ["Apps", "Games", "Services", "Settings", "Status"])
        self.assertEqual((cats[2].key, cats[2].kind, cats[2].root), ("tab:Services", "apps", ("Services",)))
        # The file may place it, and give it another icon.
        cats = views.categories([menufile.Tab("Services", "activity"), menufile.Tab("Games")])
        self.assertEqual([(c.name, c.icon) for c in cats][1:3], [("Services", "activity"), ("Games", "folder")])
        for c in views.categories():
            self.assertTrue(os.path.exists(os.path.join(ROOT, "icons", c.icon + ".svg")), c.icon)

    def test_a_tab_lists_its_folder(self):
        rows, summary = views.apps_page(INSTANCES, FOLDER_APPS, ("Games",), ("Games",), ["Games"])
        self.assertEqual([(r.kind, r.title) for r in views.visible(rows, "")], [("folder", "Dolphin"), ("folder", "Steam")])
        self.assertEqual(summary, "4 apps")
        # A path outside the tab is the tab's own folder.
        again, _ = views.apps_page(INSTANCES, FOLDER_APPS, ("Elsewhere",), ("Games",), ["Games"])
        self.assertEqual([r.key() for r in again], [r.key() for r in rows])

    def test_apps_leaves_out_the_tabs(self):
        rows, summary = views.apps_page(INSTANCES, FOLDER_APPS, (), (), ["Games"])
        self.assertEqual([r.title for r in views.visible(rows, "")], ["Steam", "Chromium"])
        self.assertEqual(summary, "1 running   2 apps")
        self.assertEqual([r.title for r in views.visible(rows, "mario")], ["Mario Kart Wii", "Super Mario Galaxy"])

    def test_every_tab_searches_every_app(self):
        rows, _ = views.apps_page(INSTANCES, FOLDER_APPS, ("Games",), ("Games",), ["Games"])
        self.assertEqual([r.title for r in views.visible(rows, "chrom")], ["Chromium"])


class Tiles(unittest.TestCase):
    """A tiles tab: every app in it, in groups by launcher, each headed by
    the launcher itself; then the apps with no launcher."""

    APPS = FOLDER_APPS + [
        {"id": "steam-570", "name": "Dota 2", "surface": "window", "under": "steam", "folder": "Games/Steam",
         "tile": "/c/dota.jpg", "banner": "/c/dota-hero.jpg", "details": "Last played today"},
        {"id": "steam-620", "name": "Portal 2", "surface": "window", "under": "steam", "folder": "Games/Steam"},
        {"id": "loose", "name": "Loose Game", "surface": "window", "folder": "Games"},
        {"id": "wiigame", "name": "Wii Sports", "surface": "window", "folder": "Games/Dolphin/Wii", "requires": ["dolphin"]},
    ]

    def rows(self, instances=INSTANCES):
        rows, summary = views.apps_page(instances, self.APPS, ("Games", "Dolphin"), ("Games",), ["Games"], flat=True)
        return views.visible(rows, ""), summary

    def test_groups_by_launcher_each_headed_by_it(self):
        rows, _ = self.rows()
        self.assertEqual([(r.kind, r.title) for r in rows], [
            ("launcher", "Dolphin"), ("item", "Wii Sports"),
            ("launcher", "Steam"), ("item", "Dota 2"), ("item", "Portal 2"),
            ("header", "Local"), ("item", "Mario Kart Wii"), ("item", "Super Mario Galaxy"),
            ("item", "Steam"), ("item", "Loose Game")])
        dolphin, steam = rows[0], rows[2]
        switch = views.Call("POST", "/v1/instances/steam/switch", leaves=True)
        self.assertEqual((steam.value, steam.call, steam.instance), ("2 games", switch, "steam"))
        self.assertEqual((dolphin.value, dolphin.call), ("1 game", views.Call("POST", "/v1/apps/dolphin/open", leaves=True)))
        self.assertIn("Dota 2", [o.title for o in steam.sheet])  # its options are the launcher's

    def test_running_first_in_a_group_and_the_state_as_second_line(self):
        rows, _ = self.rows([{"id": "steam-620", "app": "steam-620", "surface": "window", "state": "running"}])
        portal = rows[3]
        self.assertEqual((portal.title, portal.subtitle, portal.mark), ("Portal 2", "running", "positive"))
        self.assertEqual(rows[4].subtitle, "")

    def test_pictures_and_details(self):
        rows, _ = self.rows()
        dota = next(r for r in rows if r.title == "Dota 2")
        self.assertEqual((dota.tile, dota.banner, dota.details), ("/c/dota.jpg", "/c/dota-hero.jpg", "Last played today"))

    def test_filtering_still_finds_everything(self):
        rows, _ = views.apps_page(INSTANCES, self.APPS, (), ("Games",), ["Games"], flat=True)
        self.assertEqual([r.title for r in views.visible(rows, "chrom")], ["Chromium"])
        self.assertEqual([r.title for r in views.visible(rows, "portal")], ["Portal 2"])


SERVICE_APPS = APPS + [
    {"id": "jelly", "name": "Jellyfin", "surface": "background"},
    {"id": "ha", "name": "Home Assistant", "surface": "background"},
    {"id": "px", "name": "Proxy", "surface": "background"},
    {"id": "sync", "name": "Syncthing", "surface": "background", "folder": "Tools"},
]
SERVICE_INSTANCES = INSTANCES + [
    {"id": "jelly", "app": "jelly", "surface": "background", "state": "running"},
    {"id": "px", "app": "px", "surface": "background", "state": "failed"},
    {"id": "ha", "app": "ha", "surface": "background", "state": "exited"},
]


class Services(unittest.TestCase):
    def rows(self, path=()):
        rows, _ = views.apps_page(SERVICE_INSTANCES, SERVICE_APPS, path)
        return views.visible(rows, "")

    def test_background_apps_are_in_services_not_in_apps(self):
        self.assertEqual([(r.kind, r.title) for r in self.rows()],
                         [("item", "Steam"), ("folder", "Tools"), ("item", "Chromium")])
        self.assertEqual([r.title for r in self.rows(("Services",))], ["Jellyfin", "Home Assistant", "Proxy"])
        self.assertEqual([r.title for r in self.rows(("Tools",))], ["Syncthing"])

    def test_the_summary_counts_services_apart(self):
        self.assertEqual(views.apps_page(SERVICE_INSTANCES, SERVICE_APPS)[1], "1 running   2 apps   1 service")
        self.assertEqual(views.apps_page(SERVICE_INSTANCES, SERVICE_APPS, ("Services",), ("Services",), ["Services"])[1],
                         "3 services")

    def test_a_service_shows_its_state_and_acts_through_its_options(self):
        jelly, ha, px = self.rows(("Services",))
        self.assertEqual([(r.badge, r.tone) for r in (jelly, ha, px)],
                         [("running", "positive"), ("stopped", ""), ("failed", "danger")])
        for r in (jelly, ha, px):  # nothing starts or stops on one press
            self.assertEqual((r.call, r.instance, r.icon), (None, "", "server"))
        self.assertEqual([(o.title, o.call) for o in jelly.sheet],
                         [("Stop", views.Call("POST", "/v1/instances/jelly/close")),
                          ("Restart", views.Call("POST", "/v1/instances/jelly/restart"))])
        self.assertEqual([(o.title, o.call) for o in px.sheet], [("Start", views.Call("POST", "/v1/apps/px/open"))])
        self.assertEqual([o.title for o in ha.sheet], ["Start"])


AUDIO = {"available": True, "percent": 70, "muted": False, "outputs": [
    {"name": "hdmi", "description": "HDMI", "default": True},
    {"name": "usb", "description": "USB speakers", "default": False}]}
DISPLAY = {"outputs": [{"name": "HDMI-A-1", "make": "Epson", "model": "PJ", "active": True,
                        "width": 1280, "height": 800, "refresh": 59.81,
                        "modes": [{"width": 1280, "height": 800, "refresh": 59.81},
                                  {"width": 1920, "height": 1080, "refresh": 60}]},
                       {"name": "off", "active": False}],
           "gpu_memory": {"total": 4 << 30, "used": 1 << 30}}


class SettingsPage(unittest.TestCase):
    def setUp(self):
        self.rows = {r.title: r for r in views.settings_page(AUDIO, DISPLAY)}

    def test_volume_slider(self):
        v = self.rows["Volume"]
        self.assertEqual((v.kind, v.level, v.value), (views.SLIDER, 70, "70%"))
        self.assertEqual(v.step, views.action("audio.volume.set", percent="+5"))
        self.assertEqual(v.step_back, views.action("audio.volume.set", percent="-5"))

    def test_mute_and_output(self):
        self.assertEqual(self.rows["Mute"].call, views.action("audio.mute.set", muted="toggle"))
        out = self.rows["Output"]
        self.assertEqual(out.value, "HDMI")
        self.assertEqual(out.sheet[1].call, views.action("audio.output.set", output="usb"))
        self.assertEqual(out.sheet[0].badge, "in use")

    def test_resolution(self):
        r = self.rows["Resolution"]
        self.assertEqual(r.value, "1280×800 @ 59.81 Hz")
        self.assertEqual(r.sheet[0].call, views.action("display.mode", output="HDMI-A-1", mode="1920x1080@60"))
        self.assertEqual(r.sheet[1].badge, "now")

    def test_power_asks(self):
        self.assertTrue(self.rows["Turn the screen off"].confirm)

    def test_icons(self):
        self.assertEqual(self.rows["Volume"].icon, "volume-2")
        self.assertEqual(self.rows["Resolution"].icon, "monitor")
        for r in self.rows.values():
            if r.kind != views.HEADER:
                self.assertTrue(os.path.exists(os.path.join(ROOT, "icons", r.icon + ".svg")), r.icon)

    def test_background_row(self):
        look = {"mode": "month", "color": "", "image": "/pics/sea.jpg"}
        rows = {r.title: r for r in views.settings_page(AUDIO, DISPLAY, look, tokens())}
        bg = rows["Background"]
        self.assertEqual(bg.value, "Month and time of day")
        self.assertEqual(bg.sheet[0].badge, "now")
        self.assertEqual(bg.sheet[0].call, views.local("background", {"mode": "month", "color": "", "image": "/pics/sea.jpg"}))
        self.assertEqual(bg.sheet[-1].title, "Image: sea.jpg")
        gold = next(r for r in bg.sheet if r.title == "Gold")
        self.assertEqual(gold.call.body["mode"], "color")
        # A chosen color is named, and marked.
        look = dict(gold.call.body)
        rows = {r.title: r for r in views.settings_page(AUDIO, DISPLAY, look, tokens())}
        self.assertEqual(rows["Background"].value, "Gold")

    def test_no_sound_no_screen(self):
        titles = [r.title for r in views.settings_page(None, {})]
        self.assertIn("No sound server", titles)
        self.assertIn("No screen attached", titles)
        self.assertNotIn("Turn the screen off", titles)

    def test_one_output_no_choice(self):
        rows = views.settings_page({"percent": 10, "outputs": [{"name": "hdmi"}]}, {})
        self.assertNotIn("Output", [r.title for r in rows])


class StatusPage(unittest.TestCase):
    def test_rows(self):
        by = {r.title: r for r in views.status_page({"version": "2.0.0"}, DISPLAY)}
        self.assertEqual(by["Version"].value, "2.0.0")
        self.assertEqual(by["Video memory"].value, "1.0 GB of 4.0 GB")

    def test_empty(self):
        self.assertEqual([r.title for r in views.status_page({}, {})], ["hostd", "Version"])

    def test_the_connection(self):
        def rows(**network):
            return [(r.title, r.value or r.badge, r.tone) for r in views.network_rows(network)][1:]
        self.assertEqual(rows(link="cable", address="192.168.1.29", signal=None, internet=True),
                         [("Internet", "connected", "positive"), ("Cable", "in use", ""), ("Address", "192.168.1.29", "")])
        self.assertEqual(rows(link="wifi", address="192.168.1.29", signal=81, internet=False),
                         [("Internet", "no answer", "danger"), ("Wi-Fi", "signal 81%", ""), ("Address", "192.168.1.29", "")])
        self.assertEqual(rows(link="none", internet=False),
                         [("Internet", "no answer", "danger"), ("No cable and no Wi-Fi", "", "")])
        self.assertEqual(rows(link="wifi", internet=None)[0], ("Internet", "checking", ""))


class ServiceSecrets(unittest.TestCase):
    def test_a_services_secrets_are_in_its_options(self):
        app = {"id": "jupyter", "name": "Jupyter", "surface": "background",
               "secrets": [{"name": "jupyter-token", "value": "f5a7"}, {"name": "other", "value": None}]}
        row = views.service_row(app, [{"id": "jupyter", "state": "running"}], None)
        by = {r.title: r for r in row.sheet}
        self.assertEqual(by["jupyter-token"].value, "f5a7")
        self.assertEqual(by["other"].value, "not created yet")
        self.assertIsNone(by["jupyter-token"].call, "read-only: nothing happens when chosen")


class MenuFile(unittest.TestCase):
    def load(self, text, has_icon=None):
        d = tempfile.mkdtemp()
        f = os.path.join(d, "menu.toml")
        with open(f, "w") as out:
            out.write(text)
        return menufile.load(f, has_icon)

    def test_no_file_no_tabs(self):
        self.assertEqual(menufile.load("/nonexistent/menu.toml"), ([], ""))
        self.assertEqual(menufile.mtime("/nonexistent/menu.toml"), 0)

    def test_tabs_in_order(self):
        tabs, problem = self.load('[[tab]]\nfolder = "Games"\nicon = "gamepad-2"\n[[tab]]\nfolder = "/Services/"\n',
                                  has_icon=lambda n: n == "gamepad-2")
        self.assertEqual((tabs, problem), ([menufile.Tab("Games", "gamepad-2"), menufile.Tab("Services", "folder")], ""))

    def test_view(self):
        tabs, problem = self.load('[[tab]]\nfolder = "Games"\nview = "tiles"\n')
        self.assertEqual((tabs, problem), ([menufile.Tab("Games", "folder", "tiles")], ""))

    def test_an_unknown_icon_is_the_folder(self):
        self.assertEqual(self.load('[[tab]]\nfolder = "Games"\nicon = "nope"\n', lambda n: False)[0], [menufile.Tab("Games")])

    def test_problems_give_no_tabs(self):
        for text, said in (('[[tab]\n', "menu.toml"),
                           ('tab = "Games"\n', "list of tables"),
                           ('[[tab]]\nfolder = "Games/Steam"\n', "one folder"),
                           ('[[tab]]\nicon = "x"\n', "one folder"),
                           ('[[tab]]\nfolder = "Games"\n[[tab]]\nfolder = "Games"\n', "a tab already"),
                           ('[[tab]]\nfolder = "Games"\nview = "covers"\n', "list, tiles")):
            tabs, problem = self.load(text)
            self.assertEqual(tabs, [], text)
            self.assertIn(said, problem, text)


class Categories(unittest.TestCase):
    def test_every_page_has_icons(self):
        rows, _ = views.apps_page(INSTANCES, APPS)
        rows += views.status_page({}, DISPLAY, {"link": "wifi"}) + views.network_rows({"link": "none"})
        rows += views.settings_page(AUDIO, DISPLAY)
        for r in rows:
            if r.kind != views.HEADER:
                self.assertTrue(r.icon, r.title)


class Background(unittest.TestCase):
    def setUp(self):
        self.tokens = tokens()
        self.dir = tempfile.mkdtemp()
        self.file = os.path.join(self.dir, "hostd", "ui.toml")

    def light(self, hex_color):
        import colorsys
        return colorsys.rgb_to_hls(*background.rgb(hex_color))[1]

    def test_default_and_bad_files(self):
        self.assertEqual(background.load(self.file)["mode"], "month")
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write("[background]\nmode = \"color\"\ncolor = \"red\"\n")
        self.assertEqual(background.load(self.file)["mode"], "month")  # no usable color
        with open(self.file, "w") as f:
            f.write("not toml [")
        self.assertEqual(background.load(self.file)["mode"], "month")

    def test_save_and_load(self):
        setting = {"mode": "image", "color": "#203040", "image": '/pics/a "b".jpg'}
        background.save(setting, self.file)
        self.assertEqual(background.load(self.file), setting)

    def test_month_gives_the_hue(self):
        noon = datetime.datetime(2026, 12, 1, 13, 0)
        top, bottom = background.colors({"mode": "month"}, noon, self.tokens)
        r, g, b = background.rgb(top)
        self.assertGreater(r, g)  # December: red
        self.assertLess(self.light(bottom), self.light(top))
        aug = background.colors({"mode": "month"}, noon.replace(month=8), self.tokens)[0]
        r, g, b = background.rgb(aug)
        self.assertGreater(b, r)  # August: blue

    def test_night_is_darker_and_light_is_capped(self):
        day = datetime.datetime(2026, 3, 1, 14, 0)
        night = day.replace(hour=2)
        dusk = day.replace(hour=19)
        light = [self.light(background.colors({"mode": "month"}, t, self.tokens)[0]) for t in (night, dusk, day)]
        self.assertLess(light[0], light[1])
        self.assertLess(light[1], light[2])
        for m in range(1, 13):
            self.assertLessEqual(self.light(background.colors({"mode": "month"}, day.replace(month=m), self.tokens)[0]),
                                 background.MAX_LIGHT + 0.01)
        white = background.colors({"mode": "color", "color": "#ffffff"}, day, self.tokens)[0]
        self.assertLessEqual(self.light(white), background.MAX_LIGHT + 0.01)

    def test_daylight(self):
        self.assertEqual([background.daylight(h) for h in (0, 3, 13, 23)], [0, 0, 1, 0])
        self.assertTrue(0 < background.daylight(8) < 1 and 0 < background.daylight(19) < 1)

    def test_css_and_sway(self):
        now = datetime.datetime(2026, 5, 1, 12, 0)
        self.assertIn("linear-gradient(to bottom", background.css({"mode": "month"}, now, self.tokens))
        args = background.sway_bg({"mode": "month"}, now, self.tokens)
        self.assertEqual((args[:3], args[4]), (["output", "*", "bg"], "solid_color"))
        self.assertTrue(background.is_color(args[3]))
        image = {"mode": "image", "color": "", "image": "/pics/sea.jpg"}
        self.assertIn('url("file:///pics/sea.jpg")', background.css(image, now, self.tokens))
        self.assertEqual(background.sway_bg(image, now, self.tokens), ["output", "*", "bg", "/pics/sea.jpg", "fill"])


class Results(unittest.TestCase):
    def test_text(self):
        self.assertEqual(views.result_text({"status": "applied"}), "")
        self.assertEqual(views.result_text({"status": "skipped", "reason": "already"}), "Skipped: already")
        self.assertEqual(views.result_text(None), "")


class Input(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(inp.verb_for_key("Key_Return"), inp.ACTIVATE)
        self.assertEqual(inp.verb_for_key("Key_F10", shift=True), inp.ACTIONS)
        self.assertEqual(inp.verb_for_key("Key_Tab"), inp.ACTIONS, "on every keyboard; the Menu key is not")
        self.assertEqual(inp.verb_for_key("Key_Tab", shift=True), inp.PREV_TAB)
        self.assertIsNone(inp.verb_for_key("Key_A"))
        self.assertEqual(inp.verb_for_key("Key_Backspace"), inp.BACK)
        self.assertIsNone(inp.verb_for_key("Key_Backspace", typing=True))
        self.assertIsNone(inp.verb_for_key("Key_Space", typing=True))

    def test_hints(self):
        pairs = [(inp.ACTIVATE, "open"), (inp.CLOSE, "close"), (inp.BACK, "back")]
        self.assertEqual(inp.hint_text(pairs), "Enter open   Del close   Esc back")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class NoticeQueue(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.n = notices.Notices(self.clock)

    def test_at_most_three_then_the_rest(self):
        ids = [self.n.notify("a", f"n{i}") for i in range(5)]
        self.assertEqual([x.id for x in self.n.shown()], ids[:3])
        self.n.close(ids[0])
        self.assertEqual([x.id for x in self.n.shown()], ids[1:4])

    def test_critical_goes_first(self):
        for i in range(3):
            self.n.notify("a", f"n{i}")
        crit = self.n.notify("a", "fire", urgency=notices.CRITICAL)
        self.assertNotIn(crit, [x.id for x in self.n.shown()])  # no room yet
        self.n.close(1)
        self.assertEqual(self.n.shown()[0].id, crit)

    def test_replaces(self):
        a = self.n.notify("a", "one")
        self.clock.t = 5
        b = self.n.notify("a", "two", replaces_id=a)
        self.assertEqual(a, b)
        self.assertEqual((len(self.n.all), self.n.find(a).summary), (1, "two"))
        self.clock.t = 12  # 7 s after the replacement: still there
        self.assertEqual(self.n.expire(), [])
        self.clock.t = 13.5
        self.assertEqual(self.n.expire(), [a])
        # Replacing one that is gone makes a new one.
        self.assertNotEqual(self.n.notify("a", "three", replaces_id=a), a)

    def test_timeouts(self):
        quick = self.n.notify("a", "quick", expire_ms=1000)
        crit = self.n.notify("a", "crit", urgency=notices.CRITICAL)
        normal = self.n.notify("a", "normal")
        self.assertEqual(self.n.next_expiry(), 1.0)
        self.clock.t = notices.DEFAULT_TIMEOUT
        self.assertEqual(sorted(self.n.expire()), sorted([quick, normal]))
        self.assertEqual([x.id for x in self.n.shown()], [crit])
        self.clock.t = notices.CRITICAL_TIMEOUT
        self.assertEqual(self.n.expire(), [crit])
        self.assertIsNone(self.n.next_expiry())

    def test_close_unknown(self):
        self.assertFalse(self.n.close(42))

    def test_urgency_hint(self):
        self.assertEqual(notices.urgency_of({"urgency": 2}), 2)
        self.assertEqual(notices.urgency_of({"urgency": "x"}), notices.NORMAL)
        self.assertEqual(notices.urgency_of(None), notices.NORMAL)

    def test_osd(self):
        self.assertEqual(notices.osd_for({"type": "audio.volume.changed", "data": {"percent": 40}}), ("Volume", "40%", 40))
        self.assertEqual(notices.osd_for({"type": "audio.volume.changed", "data": {"muted": True}}), ("Volume", "Muted", 0))
        self.assertEqual(notices.osd_for({"type": "seat.switched", "data": {"user": "guest"}}), ("Screen", "guest", None))
        self.assertIsNone(notices.osd_for({"type": "instance.started"}))


class PagePicture(unittest.TestCase):
    """A service's page may show a picture (the remote's QR code)."""

    def picture(self, image):
        rows, _ = views.page_rows({"ok": True, "document": {"title": "R", "image": image, "sections": [
            {"title": "Scan", "rows": [{"title": "Code", "value": "1234"}, {"title": "Address"}]}]}})
        return {r.picture for r in rows if r.kind != views.HEADER}

    def test_it_shows_whichever_line_is_current(self):
        self.assertEqual(self.picture("data:image/svg+xml,x"), {"data:image/svg+xml,x"})

    def test_only_a_picture_in_the_answer_itself(self):
        for bad in (None, 5, "http://evil.example/x", "file:///x", "data:text/html,x", "data:image/png," + "x" * 300_000):
            self.assertEqual(self.picture(bad), {""}, str(bad)[:40])


class Hostile(unittest.TestCase):
    """Notifications come from any program; whatever one sends is bounded
    and shown as plain text."""

    def setUp(self):
        self.clock = Clock()
        self.n = notices.Notices(self.clock)

    def test_text_is_bounded_and_cleaned(self):
        nid = self.n.notify("a" * 500, "s" * 5000, "b" * 50000)
        n = self.n.find(nid)
        self.assertEqual((len(n.app), len(n.summary), len(n.body)), (notices.MAX_APP, notices.MAX_SUMMARY, notices.MAX_BODY))
        self.assertTrue(n.summary.endswith("…"))
        n = self.n.find(self.n.notify("x", "a\x00b\x1b[31mc\u202ed\nline", "l1\nl2\x07"))
        self.assertEqual(n.summary, "a b [31mc d line".replace("\u202e", " "))  # controls and bidi marks become spaces
        self.assertEqual(n.body, "l1\nl2 ")  # a body keeps its newlines

    def test_wrong_types_are_survived(self):
        odd = [(None, None, None, "x", "y"), (1, 2, 3, 4.5, None), ([], {}, b"", -1, 10 ** 30)]
        for app, summary, body, replaces, expire in odd:
            nid = self.n.notify(app, summary, body, replaces, NORMAL_URGENCY, expire)
            self.assertGreater(nid, 0)
            self.assertIsInstance(self.n.find(nid).summary, str)

    def test_the_queue_is_capped(self):
        for i in range(notices.MAX_QUEUE * 3):
            self.clock.t += 1  # slowly enough that no program is rate limited
            self.n.notify(f"app{i}", f"n{i}")
        self.assertLessEqual(len(self.n.all), notices.MAX_QUEUE)
        self.assertEqual(len(self.n.shown()), notices.MAX_SHOWN)

    def test_a_critical_notice_outlasts_a_flood(self):
        crit = self.n.notify("a", "fire", urgency=notices.CRITICAL)
        for i in range(notices.MAX_QUEUE * 2):
            self.clock.t += 1
            self.n.notify(f"app{i}", f"n{i}")
        self.assertIsNotNone(self.n.find(crit))

    def test_one_program_cannot_flood(self):
        ids = {self.n.notify("spam", f"msg {i}") for i in range(500)}  # no time passes
        mine = [x for x in self.n.all if x.app == "spam"]
        self.assertLessEqual(len(mine), notices.RATE_COUNT)
        self.assertLessEqual(len(ids), notices.RATE_COUNT)
        self.clock.t += notices.RATE_SECONDS + 1  # a quiet moment: it may speak again
        before = len(self.n.all)
        self.n.notify("spam", "later")
        self.assertEqual(len(self.n.all), before + 1)
        other = self.n.notify("other", "hello")
        self.assertIsNotNone(self.n.find(other))


NORMAL_URGENCY = 1


class Garbage(unittest.TestCase):
    """What hostd's socket, the settings file or the program's own
    environment send must not take the shell down."""

    def test_the_settings_file_may_be_anything(self):
        d = tempfile.mkdtemp()
        file = os.path.join(d, "ui.toml")
        for body in (b"", b"\xff\xfe\x00garbage", b"[background]\nmode = 5\n", b"[background]\nmode = \"image\"\nimage = 7\n",
                     b"x" * (1 << 20), b"[background\n", b"[background]\ncolor = \"#12\"\nmode = \"color\"\n"):
            with open(file, "wb") as f:
                f.write(body)
            look = background.load(file)
            self.assertIn(look["mode"], background.MODES, body[:20])
            if look["mode"] == "color":
                self.assertTrue(background.is_color(look["color"]))
        os.mkdir(os.path.join(d, "dir.toml"))  # a directory where a file should be
        self.assertEqual(background.load(os.path.join(d, "dir.toml"))["mode"], "month")

    def test_saving_the_setting_into_a_read_only_place_fails_cleanly(self):
        with self.assertRaises(OSError):
            background.save({"mode": "month", "color": "", "image": ""}, "/proc/hostd-nothing/ui.toml")


class Entry(unittest.TestCase):
    def test_a_missing_package_ends_with_78_and_a_clear_line(self):
        """No PySide6/gi: the unit must not restart it every two seconds."""
        import subprocess
        code = ("import runpy, sys\n"
                "sys.modules['PySide6'] = None; sys.modules['gi'] = None\n"
                "sys.argv = ['hostd-shell']\n"
                f"runpy.run_path({os.path.join(ROOT, 'hostd-shell')!r}, run_name='__main__')\n")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(out.returncode, 78, out.stderr)
        self.assertIn("a package is missing", out.stderr)
        self.assertIn("apt install --reinstall hostd", out.stderr)

    def test_the_unit_does_not_retry_a_missing_package(self):
        unit = os.path.join(os.path.dirname(ROOT), "packaging", "units", "hostd-shell.service")
        with open(unit) as f:
            self.assertIn("RestartPreventExitStatus=78", f.read())


class Theme(unittest.TestCase):
    def test_tokens_json(self):
        t = tokens()
        self.assertTrue(t["color"]["bg"].startswith("#"))
        self.assertEqual(t["units"]["type"], "px")

    def test_qml_has_no_colors_of_its_own(self):
        """Every color comes from Theme (tokens.toml)."""
        qml = os.path.join(ROOT, "qml", "Hostd")
        for name in sorted(os.listdir(qml)):
            if name.endswith(".qml") and name != "Theme.qml":
                with open(os.path.join(qml, name)) as f:
                    src = f.read()
                self.assertEqual(re.findall(r'"#[0-9a-fA-F]{3,8}"|Qt\.rgba?\(', src), [], name)


class Style(unittest.TestCase):
    """The look's guardrails: what QML may not say for itself. Text is Txt's
    (one of four roles, one line, cut with an ellipsis, never wrapping into
    what is under it); every color, corner and duration is a token; Theme.qml
    is written from tokens.toml (make tokens)."""

    QML = os.path.join(ROOT, "qml", "Hostd")
    OWN = ("Theme.qml", "Txt.qml")

    def sources(self):
        for name in sorted(os.listdir(self.QML)):
            if name.endswith(".qml") and name not in self.OWN:
                with open(os.path.join(self.QML, name)) as f:
                    yield name, re.sub(r"//.*", "", f.read())

    def test_text_is_only_txt(self):
        for name, src in self.sources():
            self.assertEqual(re.findall(r"\bText\s*\{|TextEdit\s*\{", src), [], f"{name}: text is Txt, nothing else")
            if name != "Icon.qml":  # a letter in place of an icon, sized by its square
                self.assertEqual(re.findall(r"font\.(?:pixelSize|pointSize|family)", src), [], f"{name}: Txt sets the type")
            self.assertEqual(re.findall(r"wrapMode|maximumLineCount", src), [], f"{name}: one line, elided (Txt)")

    def test_corners_and_durations_are_tokens(self):
        for name, src in self.sources():
            self.assertEqual([r for r in re.findall(r"\bradius:\s*([^\n;}]+)", src)
                              if not r.strip().startswith(("Theme.radius", "0"))], [], f"{name}: one corner (Theme.radius*)")
            self.assertEqual(re.findall(r"duration:\s*\d", src), [], f"{name}: durations are Theme.motion* (0 in the tests)")

    def test_txt_never_wraps(self):
        with open(os.path.join(self.QML, "Txt.qml")) as f:
            src = f.read()
        self.assertIn("elide: Text.ElideRight", src)
        self.assertIn("property int lines: 1", src)
        self.assertIn("maximumLineCount: lines", src)


if __name__ == "__main__":
    unittest.main()
