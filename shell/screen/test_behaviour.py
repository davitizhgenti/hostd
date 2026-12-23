"""The shell's behaviour, without drawing: verbs in, state and requests to
hostd out (Shell, the one place input turns into behaviour). And the
background's guarantee: text reads on it at every month and hour."""

import colorsys
import datetime
import os
import tempfile
import unittest

import fixtures
import harness  # the Qt application the shell's timers need
from hostd_shell import background, views
from hostd_shell.core.nav import APPS, SETTINGS, STATUS
from hostd_shell.shell import Shell


def shell(menu=None):
    """A shell on the fixture data; menu: the menu file's text (tabs)."""
    menu_path = "/nonexistent/menu.toml"
    if menu is not None:
        menu_path = os.path.join(tempfile.mkdtemp(), "menu.toml")
        with open(menu_path, "w") as f:
            f.write(menu)
    s = Shell(fixtures.FakeAPI(), harness.TOKENS, now=lambda: fixtures.NOW,
              look_path=os.path.join(tempfile.mkdtemp(), "ui.toml"), menu_path=menu_path)
    s.pointers.mouse_ms = 0  # the tests' moves are applied at once
    for c in s.menu.nav.cats:
        s.menu.refresh(c.key)
    return s


def titles(s):
    return [r.title for r in s.menu.page().rows]


def with_status_service():
    """A shell with tabs where Home Assistant says what it is doing, on its tab."""
    s = shell(fixtures.MENU)
    for a in s.api.reads["/v1/apps"]:
        if a["spec"]["id"] == "homeassistant":
            a["spec"]["status"] = {"url": "http://127.0.0.1:8481/status"}
    s.api.reads["/v1/catalog/homeassistant/status"] = fixtures.STATUS
    s.menu.refresh("tab:Services")
    s.menu.handle("right")
    s.menu.handle("right")  # the Services tab
    while s.menu.current_row().title != "Home Assistant":
        s.menu.handle("down")
    return s


class OsdShown(unittest.TestCase):
    """The OSD is an object of its own, shown for a moment."""

    def test_shown_then_hidden(self):
        osd = shell().osd
        self.assertFalse(osd.visible)
        changes = []
        osd.changed.connect(lambda: changes.append(osd.visible))
        osd.show("Volume", "70%", 70)
        self.assertEqual((osd.visible, osd.name, osd.value, osd.level), (True, "Volume", "70%", 70))
        osd.show("Screen", "guest", None)  # no bar
        self.assertEqual((osd.name, osd.level), ("Screen", -1))
        self.assertTrue(osd.timer.isActive())
        osd.hide()
        self.assertEqual(changes, [True, True, False])

    def test_changing_the_volume_shows_it(self):
        s = shell()  # hostd's event says only that the sound changed: the shell asks for the rest
        s.on_event({"type": "audio.changed"})
        self.assertEqual((s.osd.visible, s.osd.name, s.osd.value), (True, "Volume", "70%"))

    def test_an_event_shows_it(self):
        s = shell()
        s.on_event({"type": "audio.volume.changed", "data": {"percent": 40}})
        self.assertEqual((s.osd.visible, s.osd.value, s.osd.level), (True, "40%", 40))


class ServicePage(unittest.TestCase):
    """A service that says what it is doing opens a page of it when chosen."""

    def test_choosing_it_opens_the_page_and_back_returns_to_the_list(self):
        s = with_status_service()
        self.assertEqual(s.menu.state()["category"], "tab:Services")
        s.menu.handle("activate")
        self.assertTrue(s.menu.in_page())
        self.assertEqual(titles(s), ["Running now", "Fetching eurodesk", "Processing", "Next runs", "Process", "SIROP search",
                                     "Train", "Counts", "Items stored", "New today", "Sources with errors"])
        self.assertEqual(s.menu.summary, "Opportunities")
        self.assertEqual(s.menu.view, "list")
        self.assertEqual({r.kind for r in s.menu.page().rows}, {"header", "fact"})  # a fact shows its value on every row
        fetching = s.menu.page().rows[1]
        self.assertEqual((fetching.subtitle, fetching.badge, fetching.tone), ("started 2 min ago", "running", "positive"))
        self.assertEqual(s.menu.page().rows[5].tone, "danger")  # the failed source
        self.assertIn(("Esc", "back"), [(h["button"], h["what"]) for h in s.menu.hintList])
        s.menu.handle("back")
        self.assertFalse(s.menu.in_page())
        self.assertEqual((s.menu.current_row().title, s.menu.state()["category"]), ("Home Assistant", "tab:Services"))
        self.assertIn("Syncthing", titles(s))

    def test_its_options_are_still_there(self):
        s = with_status_service()
        s.menu.handle("actions")
        self.assertEqual(s.menu.state()["panel"], "options")
        self.assertEqual([r.title for r in s.menu.options_model.rows], ["Stop", "Restart"])

    def test_the_page_asks_again_while_it_is_open(self):
        s = with_status_service()
        s.menu.handle("activate")
        self.assertTrue(s.menu.page_timer.isActive())
        s.api.reads["/v1/catalog/homeassistant/status"] = {"ok": True, "document": {"title": "Opportunities", "sections": [
            {"title": "Running now", "rows": [{"title": "Idle"}]}]}}
        s.menu.window.visible = True
        s.menu._refresh_page()
        self.assertEqual(titles(s), ["Running now", "Idle"])
        s.menu.handle("back")
        self.assertFalse(s.menu.page_timer.isActive())

    def test_a_service_that_does_not_answer_is_said_so(self):
        s = with_status_service()
        s.api.reads["/v1/catalog/homeassistant/status"] = {"ok": False, "error": "does not answer"}
        s.menu.handle("activate")
        row = s.menu.page().rows[0]
        self.assertEqual((row.title, row.subtitle, row.tone), ("Not answering", "does not answer", "warning"))
        s.api.reads["/v1/catalog/homeassistant/status"] = {"ok": True, "document": {"sections": []}}
        s.menu.window.visible = True
        s.menu._refresh_page()
        self.assertEqual(titles(s), ["Nothing to report"])

    def test_leaving_the_tab_or_going_home_closes_it(self):
        s = with_status_service()
        s.menu.handle("activate")
        s.menu.handle("right")
        self.assertFalse(s.menu.in_page())
        s.menu.handle("left")
        self.assertEqual((s.menu.state()["category"], s.menu.in_page(), "Syncthing" in titles(s)), ("tab:Services", False, True))
        while s.menu.current_row().title != "Home Assistant":
            s.menu.handle("down")
        s.menu.handle("activate")
        self.assertTrue(s.menu.in_page())
        s.menu.handle("home")
        self.assertFalse(s.menu.in_page())
        self.assertEqual(s.menu.state()["category"], APPS)

    def test_a_service_with_no_status_opens_its_options_as_before(self):
        s = with_status_service()
        s.menu.handle("down")  # Syncthing: says nothing
        self.assertEqual(s.menu.current_row().title, "Syncthing")
        s.menu.handle("activate")
        self.assertEqual((s.menu.in_page(), s.menu.state()["panel"]), (False, "options"))


class Moving(unittest.TestCase):
    def test_starts_on_the_first_item(self):
        s = shell()
        self.assertEqual(s.menu.state()["category"], APPS)
        self.assertEqual(s.menu.current_row().title, "Steam")
        self.assertEqual(s.menu.section, "")  # Apps has no headers
        self.assertEqual((s.menu.offset()), (0, 0))

    def test_running_apps_folders_then_apps_once_each(self):
        s = shell()
        self.assertEqual(titles(s)[:5], ["Steam", "Chromium", "Games", "Kodi", "Jellyfin"])
        self.assertEqual(titles(s).count("Steam"), 1)
        self.assertEqual([r.mark for r in s.menu.page().rows[:3]], ["positive", "warning", ""])

    def test_down_stops_at_the_end(self):
        s = shell()
        s.menu.handle("down")
        s.menu.handle("down")
        self.assertEqual(s.menu.current_row().title, "Games")
        self.assertEqual(s.menu.offset(), (0, 2))
        for _ in range(30):
            s.menu.handle("down")
        self.assertEqual(s.menu.current_row().title, "VLC")
        for _ in range(30):
            s.menu.handle("up")
        self.assertEqual(s.menu.state()["current"], 0)

    def test_left_and_right_change_category_and_wrap(self):
        s = shell()
        for want in ("tab:Services", SETTINGS, STATUS, APPS):
            s.menu.handle("right")
            self.assertEqual(s.menu.state()["category"], want)
        s.menu.handle("left")
        self.assertEqual(s.menu.state()["category"], STATUS)

    def test_each_category_remembers_its_place(self):
        s = shell()
        s.menu.handle("down")
        s.menu.handle("right")
        s.menu.handle("left")
        self.assertEqual(s.menu.current_row().title, "Chromium")


class TheMenuStepsAside(unittest.TestCase):
    """Choosing a window app hides the menu, so the app is what is in front;
    Super (ShowMenu) while it is up puts it away."""

    def shown(self, menu=None):
        s = shell(menu)
        s.showMenu()
        self.assertTrue(s.menu.visible)
        return s

    def test_bringing_a_running_app_to_the_front_hides_it(self):
        s = self.shown()
        s.menu.handle("activate")  # Steam, running
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/instances/steam/switch", None))
        self.assertFalse(s.menu.visible)

    def test_opening_an_app_hides_it(self):
        s = self.shown()
        while s.menu.current_row().title != "Firefox":
            s.menu.handle("down")
        s.menu.handle("activate")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/apps/firefox/open", None))
        self.assertFalse(s.menu.visible)

    def test_back_to_the_app_hides_it(self):
        s = self.shown()
        s.menu.handle("back")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/windows/back", None))
        self.assertFalse(s.menu.visible)

    def test_starting_a_service_or_changing_a_setting_keeps_it(self):
        s = self.shown()
        s.menu.handle("right")  # Services
        s.menu.handle("down")
        s.menu.handle("down")  # Pi-hole, failed
        s.menu.handle("activate")
        s.menu.handle("activate")  # its Start
        self.assertEqual(s.api.sent[-1][1], "/v1/apps/pihole/open")
        self.assertTrue(s.menu.visible)
        s.menu.handle("close")  # the panel
        s.menu.handle("right")  # Settings
        s.menu.handle("activate")  # the volume
        s.menu.handle("up")
        self.assertEqual(s.api.sent[-1][1], "/v1/actions")
        self.assertTrue(s.menu.visible)

    def test_a_refused_open_keeps_it_to_say_why(self):
        s = self.shown()
        s.api.refuse = "a GPU job is running"
        s.menu.handle("activate")
        self.assertTrue(s.menu.visible)
        self.assertIn("GPU", s.menu.message)

    def test_super_while_it_is_up_puts_it_away(self):
        s = shell()
        self.assertTrue(s.toggleMenu())
        self.assertTrue(s.menu.visible)
        self.assertFalse(s.toggleMenu())
        self.assertFalse(s.menu.visible)


class Controller(unittest.TestCase):
    """A pad's verbs (core/pad.py) count only while the menu is in front;
    then the hints name its buttons."""

    def test_ignored_while_the_menu_is_not_in_front(self):
        s = shell()
        self.assertFalse(s.menu.pad("down"))
        s.showMenu()
        self.assertFalse(s.menu.pad("down"))  # shown, but without the keyboard yet
        self.assertEqual(s.menu.current_row().title, "Steam")

    def test_moves_and_names_its_buttons_until_a_key_is_used(self):
        s = shell()
        s.showMenu()
        s.menu.setMenuActive(True)
        self.assertEqual(s.menu.hintList[0]["button"], "Enter")
        self.assertTrue(s.menu.pad("down"))
        self.assertEqual(s.menu.current_row().title, "Chromium")
        self.assertEqual([h["button"] for h in s.menu.hintList], ["A", "Y"])
        s.menu.key("Key_Up", "", False)
        self.assertEqual(s.menu.hintList[0]["button"], "Enter")

    def test_a_button_on_a_real_descriptor_reaches_the_menu(self):
        """Qt's notifier calls back with two arguments (descriptor, kind):
        the press must still be read from its device, not lost to an error."""
        import os
        from types import SimpleNamespace as Ev

        from PySide6.QtCore import QCoreApplication, QEvent

        from hostd_shell import pads
        from hostd_shell.core import pad
        s = shell()
        s.showMenu()
        s.menu.setMenuActive(True)
        r, w = os.pipe()

        class Device:
            fd, name = r, "Pad"

            def close(self):
                pass

            def read(self):
                os.read(r, 64)
                return [Ev(type=pad.EV_KEY, code=pad.BTN_DPAD_DOWN, value=1),
                        Ev(type=pad.EV_KEY, code=pad.BTN_DPAD_DOWN, value=0)]
        reader = pads.Pads(s)
        reader.add("/dev/input/event99", Device(), {})
        os.write(w, b"x")
        for _ in range(5):
            QCoreApplication.processEvents()
        self.assertEqual(s.menu.current_row().title, "Chromium", "down, read from the device, moved the cursor")
        reader._drop("/dev/input/event99")  # as when it is unplugged: its notifier goes before its descriptor
        reader.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        os.close(r)
        os.close(w)

    def test_one_plugged_in_or_out_is_said_on_the_screen(self):
        from types import SimpleNamespace

        from PySide6.QtCore import QCoreApplication, QEvent

        from hostd_shell import pads
        s = shell()
        said = lambda: [r.title for r in s.notices.model.rows]  # noqa: E731
        reader = pads.Pads(s)
        reader.welcome("Xbox Controller", True)
        self.assertEqual(said(), [], "there when the shell starts: nothing to say")
        reader.running = True
        reader.welcome("Xbox Controller", True)
        self.assertEqual(said(), ["Xbox Controller connected"])
        import os
        r, w = os.pipe()
        reader.add("/dev/input/event99", SimpleNamespace(fd=r, name="Xbox Controller", close=lambda: None), {})
        reader._drop("/dev/input/event99")
        self.assertIn("Xbox Controller disconnected", said())
        reader.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        os.close(r)
        os.close(w)

    def test_guide_toggles_it(self):
        from PySide6.QtCore import QCoreApplication, QEvent

        from hostd_shell import pads
        s = shell()
        reader = pads.Pads(s)
        reader._act(["guide"])
        self.assertTrue(s.menu.visible)
        reader._act(["guide"])
        self.assertFalse(s.menu.visible)
        reader.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


class Choosing(unittest.TestCase):
    def test_choose_sends_its_call(self):
        s = shell()
        s.menu.handle("activate")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/instances/steam/switch", None))

    def test_options_panel(self):
        s = shell()
        s.menu.handle("actions")
        self.assertEqual(s.menu.state()["panel"], "options")
        self.assertEqual([r.title for r in s.menu.options_model.rows], ["Bring to front", "Close", "Big Picture", "Dota 2"])
        s.menu.handle("down")
        s.menu.handle("down")
        s.menu.handle("activate")  # Big Picture
        self.assertEqual(s.menu.state()["panel"], "")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/apps/steam/open", {"action": "bigpicture"}))

    def test_options_close_with_back_and_left(self):
        s = shell()
        for verb in ("back", "left", "actions"):
            s.menu.handle("actions")
            s.menu.handle(verb)
            self.assertEqual(s.menu.state()["panel"], "", verb)
            self.assertEqual(s.menu.state()["category"], APPS, verb)

    def test_question_defaults_to_no(self):
        s = shell()
        s.menu.handle("right")
        s.menu.handle("right")  # Settings
        while s.menu.current_row().title != "Turn the screen off":
            s.menu.handle("down")
        s.menu.handle("activate")
        self.assertIn("screen off", s.menu.state()["question"])
        self.assertFalse(s.menu.state()["yes"])
        s.menu.handle("activate")  # No: nothing sent
        self.assertEqual(s.api.sent, [])
        s.menu.handle("activate")
        s.menu.handle("right")
        s.menu.handle("activate")  # Yes
        self.assertEqual(s.api.sent[-1][2], {"type": "display.power", "args": {"on": False}})

    def test_volume_panel_changes_with_up_and_down(self):
        s = shell()
        s.menu.handle("right")
        s.menu.handle("right")  # Settings
        self.assertEqual(s.menu.current_row().title, "Volume")
        s.menu.handle("activate")
        self.assertEqual(s.menu.state()["panel"], "level")
        s.menu.handle("up")
        self.assertEqual(s.api.sent[-1][2], {"type": "audio.volume.set", "args": {"percent": "+5"}})
        s.menu.handle("down")
        self.assertEqual(s.api.sent[-1][2], {"type": "audio.volume.set", "args": {"percent": "-5"}})
        s.menu.handle("left")  # left closes the panel, it does not change category
        self.assertEqual((s.menu.state()["panel"], s.menu.state()["category"]), ("", SETTINGS))

    def test_back_goes_to_apps_then_to_the_app(self):
        s = shell()
        s.menu.handle("right")
        s.menu.handle("back")
        self.assertEqual(s.menu.state()["category"], APPS)
        s.menu.handle("back")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/windows/back", None))

    def test_close_only_on_running_apps(self):
        s = shell()
        s.menu.handle("close")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/instances/steam/close", None))
        s.menu.handle("down")
        s.menu.handle("down")  # a catalog app: nothing to close
        sent = len(s.api.sent)
        s.menu.handle("close")
        self.assertEqual(len(s.api.sent), sent)


class Filtering(unittest.TestCase):
    def test_typing_filters_apps_and_back_clears(self):
        s = shell()
        for ch in "dol":
            self.assertTrue(s.menu.key("Key_" + ch.upper(), ch, False))
        # Dolphin, and the games in its folder (the folder is searched too).
        self.assertEqual(titles(s), ["Dolphin", "Mario Kart Wii", "Super Mario Galaxy"])
        self.assertTrue(s.menu.key("Key_Backspace", "", False))
        self.assertEqual(s.menu.state()["filter"], "do")
        s.menu.handle("back")
        self.assertEqual(s.menu.state()["filter"], "")
        self.assertIn("Games", titles(s))

    def test_typing_elsewhere_is_ignored(self):
        s = shell()
        s.menu.handle("right")
        s.menu.handle("right")
        self.assertFalse(s.menu.key("Key_A", "a", False))
        self.assertEqual(s.menu.state()["filter"], "")


class Hints(unittest.TestCase):
    def test_hints_name_only_what_the_row_does(self):
        s = shell()
        what = lambda: [h["what"] for h in s.menu.hintList]  # noqa: E731
        self.assertEqual(what(), ["open", "options", "close"])  # Steam, running
        s.menu.handle("down")
        s.menu.handle("down")
        self.assertEqual(what(), ["open"])  # the Games folder
        s.menu.handle("activate")
        self.assertEqual(what(), ["open", "back"])  # a folder open: back goes up
        s.menu.handle("home")
        s.menu.handle("right")  # Services
        self.assertEqual(what(), ["options"])  # a service acts through its options
        s.menu.handle("right")
        s.menu.handle("down")
        self.assertEqual(what(), ["choose"])  # Settings: Volume

class FolderNavigation(unittest.TestCase):
    """Folders open like lists of their own; back goes up."""

    def setUp(self):
        self.s = shell()

    def go_to_games(self):
        s = self.s
        for _ in range(40):
            if s.menu.current_row().kind == "folder":
                break
            s.menu.handle("down")
        self.assertEqual(s.menu.current_row().title, "Games")
        s.menu.handle("activate")

    def test_open_drill_in_and_back_out(self):
        s = self.s
        self.go_to_games()
        self.assertEqual((list(s.menu.folderPath), s.menu.section), (["Games"], "Games"))
        self.assertEqual(titles(s)[:2], ["Dolphin", "Steam"])
        self.assertEqual(s.menu.current_row().title, "Dolphin")
        s.menu.handle("activate")
        self.assertEqual(titles(s)[:2], ["Wii", "Dolphin"])
        s.menu.handle("activate")  # Wii
        self.assertEqual(s.menu.section, "Games / Dolphin / Wii")
        self.assertEqual(s.menu.current_row().title, "Mario Kart Wii")
        s.menu.handle("back")  # up to Games / Dolphin, on Wii
        self.assertEqual((list(s.menu.folderPath), s.menu.current_row().title), (["Games", "Dolphin"], "Wii"))
        s.menu.handle("back")
        s.menu.handle("back")
        self.assertEqual((list(s.menu.folderPath), s.menu.current_row().title), ([], "Games"))
        self.assertEqual(s.api.sent, [])  # folders never asked hostd to do anything

    def test_choosing_an_app_in_a_folder_opens_it(self):
        s = self.s
        self.go_to_games()
        s.menu.handle("down")  # the Steam folder
        s.menu.handle("activate")
        self.assertEqual(titles(s)[:2], ["Dota 2", "Steam Link"])
        s.menu.handle("down")
        s.menu.handle("activate")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/apps/steam-launcher/open", None))

    def test_leaving_apps_and_home_close_folders(self):
        s = self.s
        self.go_to_games()
        s.menu.handle("right")
        s.menu.handle("left")
        self.assertEqual(list(s.menu.folderPath), [])
        self.go_to_games()
        s.menu.handle("home")
        self.assertEqual((list(s.menu.folderPath), s.menu.category), ([], 0))

    def test_back_at_the_top_still_goes_back(self):
        self.s.menu.handle("back")
        self.assertEqual(self.s.api.sent[-1], ("POST", "/v1/windows/back", None))

    def test_a_filter_searches_inside_folders(self):
        s = self.s
        for ch in "mario":
            s.menu.key("Key_" + ch.upper(), ch, False)
        found = sorted(r.title for r in views.visible(s.menu.nav.all_rows[APPS], s.menu.nav.filter))
        self.assertEqual(found, ["Mario Kart Wii", "Super Mario Galaxy"])


class Services(unittest.TestCase):
    """Background apps are in Services; they start and stop through their
    options, never on one press."""

    def open_services(self, s):
        s.menu.handle("right")
        self.assertEqual(s.menu.state()["category"], "tab:Services")

    def test_states_and_options(self):
        s = shell()
        self.open_services(s)
        self.assertEqual([(r.title, r.badge) for r in s.menu.page().rows if not r.under],
                         [("Home Assistant", "running"), ("Syncthing", "stopped"), ("Pi-hole", "failed")])
        s.menu.handle("activate")  # opens the options: nothing sent
        self.assertEqual((s.menu.state()["panel"], s.api.sent), ("options", []))
        self.assertEqual([r.title for r in s.menu.options_model.rows], ["Stop", "Restart"])
        s.menu.handle("down")
        s.menu.handle("activate")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/instances/homeassistant/restart", None))

    def test_delete_does_not_stop_a_service(self):
        s = shell()
        self.open_services(s)
        s.menu.handle("close")
        self.assertEqual(s.api.sent, [])

    def test_a_failed_one_starts_again(self):
        s = shell()
        self.open_services(s)
        s.menu.handle("down")
        s.menu.handle("down")
        s.menu.handle("activate")
        s.menu.handle("activate")  # Start
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/apps/pihole/open", None))


class Tabs(unittest.TestCase):
    """Folders the menu file marks are categories of their own."""

    def test_the_marked_folders_are_tabs_after_apps(self):
        s = shell(fixtures.MENU)
        self.assertEqual([c["name"] for c in s.menu.categories],
                         ["Apps", "Games", "Services", "Settings", "Status"])
        self.assertEqual(s.menu.categories[1]["icon"], "gamepad-2")
        self.assertEqual(titles(s)[:3], ["Steam", "Chromium", "Kodi"])  # Apps has no Games or Services folder
        s.menu.handle("right")
        self.assertEqual((s.menu.state()["category"], s.menu.category), ("tab:Games", 1))
        # A tiles tab: every game in it, in groups each headed by its launcher.
        self.assertEqual((s.menu.view, titles(s), s.menu.section),
                         ("tiles", ["Dolphin", "Mario Kart Wii", "Super Mario Galaxy", "Steam", "Dota 2",
                                    "Local", "Steam Link"], ""))
        self.assertEqual([r.kind for r in s.menu.page().rows][:4], ["launcher", "item", "item", "launcher"])
        s.menu.handle("right")
        self.assertEqual(titles(s), ["Home Assistant", "Syncthing", "Pi-hole"])

    def test_back_stops_at_the_tab(self):
        s = shell('[[tab]]\nfolder = "Games"\n')  # a list tab: its folders open
        s.menu.handle("right")
        s.menu.handle("activate")  # Dolphin
        self.assertEqual((s.menu.section, titles(s)), ("Games / Dolphin", ["Wii", "Dolphin"]))
        s.menu.handle("back")
        self.assertEqual((s.menu.state()["category"], s.menu.current_row().title), ("tab:Games", "Dolphin"))
        s.menu.handle("back")  # at the tab's top: back to Apps, as from any category
        self.assertEqual(s.menu.state()["category"], APPS)

    def test_a_launcher_with_no_games_yet_still_heads_its_group(self):
        s = shell(fixtures.MENU)
        s.api.reads["/v1/apps"].append({"spec": {"id": "ppsspp", "name": "PPSSPP", "surface": "window",
                                                 "folder": "Games/PPSSPP", "launcher": True}})
        s.api.reads["/v1/apps"].append({"spec": {"id": "plain", "name": "Plain Game", "surface": "window", "folder": "Games"}})
        s.menu.refresh("tab:Games")
        s.menu.handle("right")
        rows = s.menu.page().rows
        self.assertEqual([(r.title, r.kind, r.value) for r in rows if r.title in ("PPSSPP", "Plain Game")],
                         [("PPSSPP", "launcher", "0 games"), ("Plain Game", "item", "")])
        self.assertLess(titles(s).index("PPSSPP"), titles(s).index("Local"))  # a group, not among the others

    def test_moving_through_groups_and_opening_a_launcher(self):
        s = shell(fixtures.MENU)
        s.menu.handle("right")
        self.assertEqual((s.menu.current_row().title, s.menu.focus["subtitle"]), ("Dolphin", "2 games"))
        s.menu.handle("down")  # Mario Kart Wii: its banner and details on the right
        focus = s.menu.focus
        self.assertEqual((focus["title"], focus["banner"], focus["details"], focus["launcher"]),
                         ("Mario Kart Wii", "file://" + fixtures.BANNER_A, "Last played 12 February 2026 · 3.1 GB", False))
        self.assertEqual(s.menu.offset(), (1, 0))  # the launcher above, as high as a header
        for _ in range(3):
            s.menu.handle("down")  # onto Steam, down its line of games, over the Local label
        self.assertEqual((s.menu.current_row().title, s.menu.offset()), ("Steam Link", (3, 2)))  # a wall: lines, not rows
        s.menu.handle("up")
        s.menu.handle("up")  # Steam, the launcher
        self.assertEqual(s.menu.current_row().title, "Steam")
        s.menu.handle("activate")  # running: brought to the front
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/instances/steam/switch", None))
        self.assertEqual([h["what"] for h in s.menu.hintList], ["open", "options", "close"])

    def test_left_and_right_walk_along_a_line_and_leave_at_its_end(self):
        s = shell(fixtures.MENU)
        s.menu.handle("right")
        s.menu.handle("down")  # Mario Kart Wii, the line's first tile
        s.menu.handle("right")
        self.assertEqual((s.menu.current_row().title, s.menu.state()["category"]), ("Super Mario Galaxy", "tab:Games"))
        s.menu.handle("left")
        self.assertEqual(s.menu.current_row().title, "Mario Kart Wii")
        s.menu.handle("left")  # the line's start: on to the previous category
        self.assertEqual(s.menu.state()["category"], "apps")
        s.menu.handle("right")  # back on Games, where it was: Mario Kart Wii
        s.menu.handle("right")
        s.menu.handle("right")  # the line's end: the next category
        self.assertEqual(s.menu.state()["category"], "tab:Services")

    def test_typing_in_a_tab_searches_every_app(self):
        s = shell(fixtures.MENU)
        s.menu.handle("right")
        for ch in "kodi":
            self.assertTrue(s.menu.key("Key_" + ch.upper(), ch, False))
        self.assertEqual(titles(s), ["Kodi"])
        s.menu.handle("right")  # leaving clears it
        self.assertEqual((s.menu.state()["filter"], s.menu.state()["category"]), ("", "tab:Services"))

    def test_changing_the_file_changes_the_tabs(self):
        s = shell(fixtures.MENU)
        changed = []
        s.menu.categoriesChanged.connect(lambda: changed.append(1))
        s.menu.handle("right")
        s.menu.handle("right")  # Services
        with open(s.menu.menu_path, "w") as f:
            f.write('[[tab]]\nfolder = "Games"\n')
        os.utime(s.menu.menu_path, ns=(1, 1))  # a change the clock cannot miss
        s.menu.reload_menu()
        self.assertEqual(changed, [1])
        self.assertEqual([c["name"] for c in s.menu.categories], ["Apps", "Games", "Services", "Settings", "Status"])
        self.assertEqual(s.menu.state()["category"], "tab:Services")  # it is a tab without the file too
        self.assertEqual(s.menu.categories[1]["icon"], "folder")
        with open(s.menu.menu_path, "w") as f:
            f.write("[[tab]]\nfolder = 3\n")
        os.utime(s.menu.menu_path, ns=(2, 2))
        s.menu.reload_menu()
        self.assertEqual(len(s.menu.categories), 4)
        self.assertIn("menu.toml", s.menu.message)


class Mouse(unittest.TestCase):
    """The mouse has a pointer: hovering never moves the selection, a click
    opens the row clicked, the wheel moves the selection."""

    def setUp(self):
        self.s = shell()

    def test_moving_shows_the_pointer_and_it_fades(self):
        s = self.s
        self.assertFalse(s.pointers.pointer["visible"])
        s.pointers.mouseAt(900, 270, 1920, 1080)  # where it was when the menu opened: no pointer yet
        self.assertFalse(s.pointers.pointer["visible"])
        s.pointers.mouseAt(901, 270, 1920, 1080)  # a hover with no movement
        self.assertFalse(s.pointers.pointer["visible"])
        s.pointers.mouseAt(960, 270, 1920, 1080)
        p = s.pointers.pointer
        self.assertEqual((p["x"], p["y"], p["visible"]), (0.5, 0.25, True))
        self.assertTrue(s.pointers._fade.isActive())
        s.pointers._fade.timeout.emit()  # three seconds without moving
        self.assertFalse(s.pointers.pointer["visible"])

    def test_a_slow_hand_shows_it_too(self):
        s = self.s
        for x in range(900, 906):  # a pixel at a time
            s.pointers.mouseAt(x, 270, 1920, 1080)
        self.assertTrue(s.pointers.pointer["visible"])

    def test_a_flood_of_moves_is_applied_once_per_frame_and_the_last_one_wins(self):
        s = self.s
        s.pointers.mouse_ms = 50
        s.pointers.mouseAt(0, 0, 1000, 1000)  # the first sample is where it already was
        s.pointers.mouseAt(100, 100, 1000, 1000)  # applied at once
        self.assertEqual(s.pointers.pointer["x"], 0.1)
        for x in range(110, 200, 10):  # a thousand a second: the rest wait their turn
            s.pointers.mouseAt(x, 100, 1000, 1000)
        self.assertEqual(s.pointers.pointer["x"], 0.1)
        self.assertTrue(s.pointers._mouse_timer.isActive())
        s.pointers._mouse_timer.timeout.emit()
        self.assertEqual(s.pointers.pointer["x"], 0.19)  # where it ended up, not where it was

    def test_moving_changes_not_the_hover_list(self):
        s = self.s
        told = []
        s.pointers.hoversChanged.connect(lambda: told.append("hovers"))
        s.pointers.mouseAt(0, 0, 1000, 1000)
        for x in range(100, 140, 10):
            s.pointers.mouseAt(x, 100, 1000, 1000)
        self.assertEqual(told, [])  # nothing under it: rows are not rebuilt
        s.pointers.hover(1)
        self.assertEqual(told, ["hovers"])
        s.pointers.mouseAt(500, 100, 1000, 1000)
        self.assertEqual(told, ["hovers"])  # moved over the same row

    def test_a_key_puts_it_away(self):
        s = self.s
        s.showMenu()
        s.menu.setMenuActive(True)
        s.pointers.mouseAt(90, 90, 1000, 1000)
        s.pointers.mouseAt(100, 100, 1000, 1000)
        self.assertTrue(s.pointers.pointer["visible"])
        s.menu.key("Key_Down", "", False)
        self.assertFalse(s.pointers.pointer["visible"])

    def test_the_button_down_fills_it(self):
        s = self.s
        s.pointers.mouseAt(10, 10, 100, 100)
        s.pointers.mouseAt(20, 20, 100, 100)
        s.pointers.mouseDown(True)
        self.assertTrue(s.pointers.pointer["down"])
        s.pointers.mouseDown(False)
        self.assertFalse(s.pointers.pointer["down"])

    def test_clicking_a_row_makes_it_current_and_opens_it(self):
        s = self.s
        s.pointers.hover(1)  # hovering moves nothing
        self.assertEqual(s.menu.current_row().title, "Steam")
        s.menu.clickItem(1, "left")
        self.assertEqual(s.menu.current_row().title, "Chromium")
        self.assertEqual(s.api.sent[-1], ("POST", "/v1/instances/chromium/switch", None))

    def test_a_right_click_opens_the_options_of_the_row_under_the_pointer(self):
        s = self.s
        s.pointers.hover(1)
        s.menu.mouseButton("right")
        self.assertEqual((s.menu.state()["panel"], s.menu.current_row().title), ("options", "Chromium"))
        s.menu.mouseButton("back")
        self.assertEqual(s.menu.state()["panel"], "")
        s.pointers.hover(-1)
        s.menu.mouseButton("right")  # over no row: the current one's options
        self.assertEqual((s.menu.state()["panel"], s.menu.current_row().title), ("options", "Chromium"))

    def test_clicks_on_headers_and_during_a_panel_do_nothing(self):
        s = self.s
        s.menu.clickItem(99, "left")
        s.menu.handle("actions")
        sent = len(s.api.sent)
        s.menu.clickItem(2, "left")
        self.assertEqual((len(s.api.sent), s.menu.state()["panel"]), (sent, "options"))

    def test_the_other_buttons(self):
        s = self.s
        s.menu.mouseButton("forward")
        self.assertEqual(s.menu.state()["category"], "tab:Services")
        s.menu.mouseButton("middle")
        self.assertEqual(s.menu.state()["category"], APPS)

    def test_the_wheel(self):
        s = self.s
        s.menu.wheel(0, -120)
        self.assertEqual(s.menu.current_row().title, "Chromium")
        s.menu.wheel(-120, 0)
        self.assertEqual(s.menu.state()["category"], "tab:Services")


class MenuWindow(unittest.TestCase):
    def test_hiding_closes_its_panel(self):
        s = shell()
        s.showMenu()
        self.assertTrue(s.menu.visible)
        s.menu.handle("actions")
        s.hideMenu()
        self.assertEqual((s.menu.visible, s.menu.state()["panel"]), (False, ""))


def contrast(a, b):
    def lum(hex_color):
        def ch(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        r, g, bl = (ch(x) for x in background.rgb(hex_color))
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Readability(unittest.TestCase):
    """Text reads on every background the shell can draw: body text at
    4.5:1 at least, muted text at 3:1, on both ends of the gradient."""

    def check(self, look, now, where):
        text, muted = harness.TOKENS["color"]["text"], harness.TOKENS["color"]["text-muted"]
        for end in background.colors(look, now, harness.TOKENS):
            self.assertGreaterEqual(contrast(text, end), 4.5, f"{where}: text on {end}")
            self.assertGreaterEqual(contrast(muted, end), 3.0, f"{where}: muted text on {end}")

    def test_every_month_and_hour(self):
        for month in range(1, 13):
            for hour in range(24):
                now = datetime.datetime(2026, month, 1, hour, 0)
                self.check({"mode": "month", "color": "", "image": ""}, now, f"{now:%b %H}h")

    def test_every_fixed_color(self):
        look = {"mode": "month", "color": "", "image": ""}
        for name, setting in background.choices(look, harness.TOKENS):
            if setting["mode"] == "color":
                self.check(setting, fixtures.NOW, name)

    def test_a_light_color_is_darkened(self):
        self.check({"mode": "color", "color": "#ffffff", "image": ""}, fixtures.NOW, "white")
        _h, light, _s = colorsys.rgb_to_hls(*background.rgb(
            background.colors({"mode": "color", "color": "#ffffff", "image": ""}, fixtures.NOW, harness.TOKENS)[0]))
        self.assertLessEqual(light, background.MAX_LIGHT + 0.01)


class Models(unittest.TestCase):
    def test_same_rows_update_in_place(self):
        s = shell()
        model = s.menu.pages[APPS]
        resets = []
        model.modelReset.connect(lambda: resets.append(1))
        s.menu.refresh(APPS)
        self.assertEqual(resets, [])  # same items: data changed, no reset
        s.api.reads["/v1/instances"] = []
        s.menu.refresh(APPS)
        self.assertEqual(resets, [1])
        self.assertEqual(s.menu.current_row().title, "Steam")  # the same app, no longer first
        self.assertEqual(titles(s)[:2], ["Games", "Steam"])

    def test_roles(self):
        s = shell()
        model = s.menu.pages[APPS]
        names = {bytes(v).decode(): k for k, v in model.roleNames().items()}
        steam = model.index(0)
        self.assertEqual(model.data(steam, names["title"]), "Steam")
        self.assertEqual(model.data(steam, names["appIcon"]), fixtures.APP_ICON)
        self.assertEqual(model.data(steam, names["mark"]), "positive")
        self.assertEqual(model.data(model.index(2), names["kind"]), views.FOLDER)


def said(s):
    return [n.summary for n in s.notices.queue.shown()]


class Connection(unittest.TestCase):
    def test_a_lost_connection_is_said_once_and_its_return_replaces_it(self):
        s = shell()
        s.menu.loader.refresh_watched({"/v1/network"})
        self.assertEqual((s.strip.connection["text"], said(s)), ("Cable", []))
        s.api.reads["/v1/network"].update(internet=False)
        s.on_event({"type": "network.changed"})
        self.assertEqual((s.strip.connection["text"], s.strip.connection["off"]), ("No internet", True))
        s.on_event({"type": "network.changed"})  # nothing new
        self.assertEqual(said(s), ["No internet"])
        s.api.reads["/v1/network"].update(link="wifi", internet=True)
        s.on_event({"type": "network.changed"})
        self.assertEqual(s.strip.connection, {"icon": "wifi", "text": "Wi-Fi", "off": False})
        self.assertEqual(said(s), ["Internet is back"])


if __name__ == "__main__":
    unittest.main()
