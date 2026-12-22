"""Which screen the shell draws on (core/screens.py)."""

import importlib.util
import pathlib
import unittest
from importlib.machinery import SourceFileLoader
from typing import ClassVar

from hostd_shell.core import screens

FILE = str(pathlib.Path(__file__).resolve().parent.parent.parent / "packaging" / "screens")
SPEC = importlib.util.spec_from_loader("packaged_screens", SourceFileLoader("packaged_screens", FILE))
packaged = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(packaged)


class TheTv(unittest.TestCase):
    def test_the_tv_over_the_laptops_own_panel(self):
        self.assertEqual(screens.tv(["eDP-1", "HDMI-A-1"]), "HDMI-A-1")
        self.assertEqual(screens.tv(["LVDS-1", "DP-2"]), "DP-2")

    def test_the_panel_when_it_is_the_only_one(self):
        self.assertEqual(screens.tv(["eDP-1"]), "eDP-1")

    def test_the_first_of_several_external_ones(self):
        self.assertEqual(screens.tv(["HDMI-A-1", "DP-1"]), "HDMI-A-1")

    def test_none_without_screens(self):
        self.assertIsNone(screens.tv([]))


class Packaged(unittest.TestCase):
    """/usr/lib/hostd/screens: what follows from the screens that are on."""

    CARD: ClassVar = {"id": 53, "info": {"props": {"media.class": "Audio/Device"}, "params": {
        "Profile": [{"name": "output:analog-stereo+input:analog-stereo"}],
        "EnumProfile": [{"index": 0, "name": "off", "available": "yes", "priority": 0},
                        {"index": 1, "name": "output:analog-stereo+input:analog-stereo", "available": "yes", "priority": 6565},
                        {"index": 3, "name": "output:hdmi-stereo+input:analog-stereo", "available": "yes", "priority": 5965},
                        {"index": 5, "name": "output:hdmi-stereo-extra1", "available": "no", "priority": 5700},
                        {"index": 22, "name": "pro-audio", "available": "unknown", "priority": 1}]}}}

    def test_the_panel_mirrors_the_tv(self):
        self.assertEqual(packaged.plan(["eDP-1", "HDMI-A-1"]), ("eDP-1", "HDMI-A-1"))
        self.assertIsNone(packaged.plan(["eDP-1"]))
        self.assertIsNone(packaged.plan(["HDMI-A-1"]))

    def test_sound_goes_to_the_tv_and_back(self):
        self.assertEqual(packaged.sound([self.CARD], tv=True), [("53", "3")])
        self.assertEqual(packaged.sound([self.CARD], tv=False), [], "on the laptop's speakers already")
        on_tv = {**self.CARD, "info": {**self.CARD["info"], "params": {
            **self.CARD["info"]["params"], "Profile": [{"name": "output:hdmi-stereo+input:analog-stereo"}]}}}
        self.assertEqual(packaged.sound([on_tv], tv=True), [])
        self.assertEqual(packaged.sound([on_tv], tv=False), [("53", "1")])

    def test_a_tv_without_sound_or_a_card_without_hdmi_changes_nothing(self):
        profiles = [{"index": 1, "name": "output:analog-stereo", "available": "yes", "priority": 9},
                    {"index": 2, "name": "output:hdmi-stereo", "available": "no", "priority": 5}]
        silent = {"id": 1, "info": {"props": {"media.class": "Audio/Device"}, "params": {
            "Profile": [{"name": "output:analog-stereo"}], "EnumProfile": profiles}}}
        self.assertEqual(packaged.sound([silent, {"id": 2}, {"id": 3, "info": None}], tv=True), [])


if __name__ == "__main__":
    unittest.main()
