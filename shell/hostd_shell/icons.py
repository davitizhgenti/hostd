"""Icons for QML, as images: image://icons/hostd/NAME/RRGGBB,
image://icons/app/NAME, and the menu's wave: image://icons/wave/RRGGBB/RRGGBB.

hostd's own icons (icons/, from Lucide, ISC license) are strokes in
currentColor: they are drawn in the color asked for, with thinner strokes
than Lucide's default. An app's icon is its desktop entry's: a name in the
icon theme (Flatpak's exported icons included) or a file. Drawing happens
here, not in a shader, so every renderer shows the same.
"""

import os

from PySide6.QtCore import QBuffer, QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QImageReader
from PySide6.QtQuick import QQuickImageProvider

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons")
STROKE = "1.5"
DEFAULT_SIZE = 64
FLATPAK_ICONS = (os.path.expanduser("~/.local/share/flatpak/exports/share/icons"),
                 "/var/lib/flatpak/exports/share/icons")


def svg(name, color):
    """hostd's icon name as SVG in color ("#rrggbb"); None if there is none."""
    if not name or "/" in name or name.startswith("."):
        return None
    try:
        with open(os.path.join(HERE, name + ".svg")) as f:
            src = f.read()
    except OSError:
        return None
    return src.replace("currentColor", color).replace('stroke-width="2"', f'stroke-width="{STROKE}"')


WAVE_W, WAVE_H = 1920, 240
# Each line: (height of its middle, (cycles, amplitude, phase) twice, stroke opacity).
WAVE_LINES = ((0.40, (1, 0.22, 0.0), (2, 0.08, 1.3), 0.24), (0.55, (1, 0.20, 0.7), (3, 0.06, 0.2), 0.13),
              (0.68, (2, 0.12, 2.1), (1, 0.10, 0.9), 0.08))


def wave_y(x, line):
    import math
    mid, (c1, a1, p1), (c2, a2, p2), _ = line
    t = 2 * math.pi * x / WAVE_W
    return WAVE_H * (mid + a1 * math.sin(c1 * t + p1) + a2 * math.sin(c2 * t + p2))


def wave_svg(color_a, color_b):
    """The wave behind the menu: a ribbon and three lines, each a whole
    number of cycles across, so two side by side scroll without a seam."""
    xs = range(0, WAVE_W + 1, 16)
    lines = [" ".join(f"{'M' if i == 0 else 'L'}{x} {wave_y(x, ln):.1f}" for i, x in enumerate(xs)) for ln in WAVE_LINES]
    top, bottom = WAVE_LINES[0], WAVE_LINES[1]
    ribbon = (" ".join(f"{'M' if i == 0 else 'L'}{x} {wave_y(x, top):.1f}" for i, x in enumerate(xs))
              + " " + " ".join(f"L{x} {wave_y(x, bottom):.1f}" for x in reversed(xs)) + " Z")
    strokes = "".join(f'<path d="{d}" fill="none" stroke="#ffffff" stroke-opacity="{ln[3]}" stroke-width="1.5"/>'
                      for d, ln in zip(lines, WAVE_LINES, strict=True))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WAVE_W}" height="{WAVE_H}" viewBox="0 0 {WAVE_W} {WAVE_H}">'
            f'<defs><linearGradient id="r" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="{color_a}" stop-opacity="0.05"/><stop offset="0.5" stop-color="{color_a}" '
            f'stop-opacity="0.16"/><stop offset="1" stop-color="{color_b}" stop-opacity="0.05"/></linearGradient></defs>'
            f'<path d="{ribbon}" fill="url(#r)"/>{strokes}</svg>')


def render_svg(src, size):
    data = QByteArray(src.encode())
    buf = QBuffer(data)
    buf.open(QBuffer.ReadOnly)
    reader = QImageReader(buf, QByteArray(b"svg"))
    reader.setScaledSize(size)
    img = reader.read()
    return img


def setup_theme():
    paths = list(QIcon.themeSearchPaths())
    for p in FLATPAK_ICONS:
        if os.path.isdir(p) and p not in paths:
            paths.append(p)
    QIcon.setThemeSearchPaths(paths)
    if not QIcon.themeName():
        QIcon.setThemeName("hicolor")


def app_icon(name):
    """The app's QIcon, or None."""
    if not name:
        return None
    if os.path.isabs(name):
        return QIcon(name) if os.path.isfile(name) else None
    icon = QIcon.fromTheme(name)
    return None if icon.isNull() else icon


class IconProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        setup_theme()

    def requestImage(self, ident, size, requested):  # noqa: N802 - Qt's name
        want = requested if requested.isValid() and requested.width() > 0 else QSize(DEFAULT_SIZE, DEFAULT_SIZE)
        kind, _, rest = ident.partition("/")
        img = None
        if kind == "hostd":
            name, _, color = rest.partition("/")
            src = svg(name, "#" + (color or "ffffff"))
            if src is not None:
                img = render_svg(src, want)
        elif kind == "wave":
            a, _, b = rest.partition("/")
            img = render_svg(wave_svg("#" + a, "#" + (b or a)), want)
        elif kind == "app":
            icon = app_icon(rest)
            if icon is not None:
                img = icon.pixmap(want).toImage()
        if img is None or img.isNull():
            img = QImage(want, QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
        return img

