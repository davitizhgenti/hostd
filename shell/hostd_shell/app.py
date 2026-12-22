"""The shell's process: one Qt application drawing every surface (the
menu, the background, notices, the OSD) from one Shell."""

import json
import os
import sys

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from hostd_shell.daemon import Daemon
from hostd_shell.icons import IconProvider, app_icon, svg
from hostd_shell.shell import Shell

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QML = os.path.join(HERE, "qml")
SURFACES = ("Background", "NoticeLayer", "OsdLayer", "Menu")
BASE_HEIGHT, MIN_SCALE = 1080, 0.7


EX_CONFIG = 78  # the unit does not restart on this: retrying cannot help


def layer_shell_present():
    """Whether the layer-shell QML module is installed (notices, OSD and the
    background need it)."""
    from PySide6.QtCore import QLibraryInfo
    paths = [QLibraryInfo.path(QLibraryInfo.QmlImportsPath), *os.environ.get("QML_IMPORT_PATH", "").split(":")]
    return any(os.path.isdir(os.path.join(p, "org", "kde", "layershell")) for p in paths if p)


def tokens():
    with open(os.path.join(HERE, "tokens.json")) as f:
        return json.load(f)


def scale_for(height):
    return max(MIN_SCALE, (height or BASE_HEIGHT) / BASE_HEIGHT)


def engine_for(app, shell):
    """A QML engine with the Hostd module and the icons. Each surface is
    given what it draws from as properties (see initial_properties): no
    context properties, so the QML stays typed and lintable."""
    engine = QQmlApplicationEngine()
    engine.addImportPath(QML)
    engine.addImageProvider("icons", IconProvider())
    engine.warnings.connect(lambda ws: [print("hostd-shell: qml:", w.toString(), file=sys.stderr) for w in ws])
    theme = engine.singletonInstance("Hostd", "Theme")
    screen = app.primaryScreen()
    theme.setProperty("scale", scale_for(screen.size().height() if screen else BASE_HEIGHT))
    theme.setProperty("screenWidth", screen.size().width() if screen else 1920)
    return engine


def place(app, engine):
    """Every surface on the TV (core/screens.py), sized for it. A layer surface
    is tied to its screen when it is shown: one that moves is hidden and shown
    again there. Run again whenever a screen comes or goes."""
    from hostd_shell.core import screens
    by_name = {s.name(): s for s in app.screens()}
    name = screens.tv(list(by_name))
    if name is None:
        return
    screen = by_name[name]
    theme = engine.singletonInstance("Hostd", "Theme")
    theme.setProperty("scale", scale_for(screen.size().height()))
    theme.setProperty("screenWidth", screen.size().width())
    for window in engine.rootObjects():
        if window.screen() is screen:
            continue
        shown = window.isVisible()
        if shown:
            window.setVisible(False)
        window.setScreen(screen)
        if shown:
            window.setVisible(True)


def initial_properties(name, shell):
    """What a surface draws from."""
    return {"Menu": {"shell": shell}, "Background": {"look": shell.backdrop}, "OsdLayer": {"display": shell.osd},
            "NoticeLayer": {"queue": shell.notices}, "Gallery": {"look": shell.backdrop}}[name]


def load(engine, name, shell):
    engine.setInitialProperties(initial_properties(name, shell))
    engine.load(QUrl.fromLocalFile(os.path.join(QML, "Hostd", name + ".qml")))
    return bool(engine.rootObjects())


def run(argv):
    app = QGuiApplication(argv)
    app.setApplicationName("hostd-shell")
    app.setDesktopFileName("hostd-menu")  # the surfaces' app_id (the menu, notices, OSD)
    t = tokens()
    app.setFont(QFont(t["font"]["text"]))
    daemon = Daemon()
    shell = Shell(None, t, daemon=daemon, has_icon=lambda name: app_icon(name) is not None,
                  has_tab_icon=lambda name: svg(name, "#000000") is not None)

    from hostd_shell.bus import SHELL_NAME, Bus  # the session bus: not needed by the tests

    def lost(name):
        print(f"hostd-shell: another program has {name}", file=sys.stderr)
        if name == SHELL_NAME:
            app.quit()

    engine = engine_for(app, shell)
    if "--gallery" in argv:
        surfaces = ("Gallery",)
    else:
        app.bus = Bus(shell, on_lost=lost)
        surfaces = SURFACES
    if "--gallery" not in argv and not layer_shell_present():
        print("hostd-shell: the layer-shell QML module is missing (qml6-module-org-kde-layershell): "
              "reinstall hostd (sudo apt install --reinstall hostd)", file=sys.stderr)
        return EX_CONFIG
    for name in surfaces:
        if not load(engine, name, shell):
            print(f"hostd-shell: cannot load {name}.qml", file=sys.stderr)
            return 1
    place(app, engine)
    for change in (app.screenAdded, app.screenRemoved):  # the TV plugged in or out
        change.connect(lambda _screen: QTimer.singleShot(0, lambda: place(app, engine)))
    shell.start()
    if "--gallery" not in argv:
        from hostd_shell import pads
        app.pads = pads.start(shell, app)
    if "--menu" in argv:
        shell.showMenu()  # for trying it out: the menu without hostd's launcher
    return app.exec()
