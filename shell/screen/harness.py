"""Renders the shell's surfaces offscreen, deterministically, for the
layout and golden tests: Qt's offscreen platform and software renderer,
no animation (Theme.animate = 0), a fixed time and the fixture data.

    with Screen((1920, 1080)) as s:
        s.verb("down")
        s.rect("itemTitle/1")   # where it is, in the window
        s.grab().save(...)
"""

import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"
os.environ.setdefault("QT_SCALE_FACTOR", "1")
os.environ.setdefault("TZ", "UTC")

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(HERE)  # the shell
sys.path.insert(0, SHELL)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(SHELL, "tests"))  # fixtures.py, shared with the unit tests

from PySide6.QtCore import QCoreApplication, QEvent, QRectF  # noqa: E402
from PySide6.QtGui import QFont, QGuiApplication  # noqa: E402

import fixtures  # noqa: E402
from hostd_shell import app as shellapp  # noqa: E402
from hostd_shell.shell import Shell  # noqa: E402

APP = QGuiApplication.instance() or QGuiApplication([])
APP.setDesktopFileName("hostd-menu")
TOKENS = shellapp.tokens()
APP.setFont(QFont(TOKENS["font"]["text"]))
SIZES = {"1280x800": (1280, 800), "1920x1080": (1920, 1080), "3840x2160": (3840, 2160)}


class Screen:
    """One surface (Menu, NoticeLayer, OsdLayer, Background, Gallery) at a size."""

    def __init__(self, size, surface="Menu", reads=None, look=None, tabs=False):
        self.size = size
        self.dir = tempfile.TemporaryDirectory()
        look_path = os.path.join(self.dir.name, "ui.toml")
        if look is not None:
            from hostd_shell import background
            background.save(look, look_path)
        menu_path = os.path.join(self.dir.name, "menu.toml")
        if tabs:  # the fixture's tabs: Games and Services
            with open(menu_path, "w") as f:
                f.write(fixtures.MENU)
        self.api = fixtures.FakeAPI(reads)
        self.shell = Shell(self.api, TOKENS, now=lambda: fixtures.NOW, look_path=look_path, menu_path=menu_path)
        self.shell.pointers.mouse_ms = 0  # the tests' moves are applied at once
        self.warnings = []
        self.engine = shellapp.engine_for(APP, self.shell)
        self.engine.warnings.connect(lambda ws: self.warnings.extend(w.toString() for w in ws))
        theme = self.engine.singletonInstance("Hostd", "Theme")
        theme.setProperty("scale", shellapp.scale_for(size[1]))
        theme.setProperty("screenWidth", size[0])
        theme.setProperty("animate", 0)
        for c in self.shell.menu.nav.cats:
            self.shell.menu.refresh(c.key)
        self.shell.menu.loader.refresh_watched({"/v1/network"})
        shellapp.load(self.engine, surface, self.shell)
        roots = self.engine.rootObjects()
        if not roots:
            raise RuntimeError(f"{surface}.qml did not load: {self.warnings}")
        self.window = roots[-1]
        if surface in ("Menu", "Gallery"):  # the full-screen ones; layers size themselves
            self.window.setWidth(size[0])
            self.window.setHeight(size[1])
        if surface == "Menu":
            self.shell.showMenu()
        else:
            self.window.setVisible(True)
        self.settle()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        # The windows go before the engine, and the shell after both: QML
        # bound to it must not see it vanish.
        self.window.setVisible(False)
        for root in self.engine.rootObjects():
            root.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.dir.cleanup()
        self.engine = self.window = None

    def settle(self, rounds=4):
        """Runs events, then draws a frame: Qt lays views out (polish) only
        before drawing, and the tests measure what is drawn."""
        for _ in range(rounds):
            QCoreApplication.processEvents()
        if getattr(self, "window", None) is not None and self.window.isVisible():
            self.window.grabWindow()
            for _ in range(rounds):
                QCoreApplication.processEvents()

    # --- driving it ---

    def mute_hover(self):
        """The offscreen platform reports a mouse of its own at (8, 8) now and
        then: the window ignores it, so the tests drive the pointer alone."""
        from PySide6.QtCore import QObject
        self.window.findChild(QObject, "pointerTracker").setProperty("enabled", False)

    def verb(self, *verbs):
        for v in verbs:
            self.shell.menu.handle(v)
            self.settle()

    def key(self, name, text=""):
        took = self.shell.menu.key(name, text, False)
        self.settle()
        return took

    # --- reading it ---

    def items(self):
        """Every item in the window with an objectName, by name."""
        out = {}

        def walk(item):
            name = item.objectName()
            if name:
                out.setdefault(name, item)
            for child in item.childItems():
                walk(child)
        walk(self.window.contentItem())
        return out

    def item(self, name):
        found = self.items().get(name)
        if found is None:
            raise KeyError(f"no item {name!r} on screen")
        return found

    def rect(self, name_or_item):
        it = self.item(name_or_item) if isinstance(name_or_item, str) else name_or_item
        r = it.mapRectToScene(QRectF(0, 0, it.width(), it.height()))
        return (r.x(), r.y(), r.width(), r.height())

    def shown(self, name_or_item):
        """Whether it is drawn: visible, not see-through, inside the window."""
        it = self.item(name_or_item) if isinstance(name_or_item, str) else name_or_item
        if not it.isVisible():
            return False
        p, opacity = it, 1.0
        while p is not None:
            opacity *= p.opacity()
            p = p.parentItem()
        return opacity > 0.01

    def grab(self):
        return self.window.grabWindow()
