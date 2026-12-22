"""Connects: what is over the picture (core.View) → shapes, and those
→ mpv's drawing (ASS) or a page's (SVG), in the menu's look: its colors, type, spacing and corner are
shell/tokens.toml's (tokens.json, written by scripts/tokens.py)."""

import html
import json
import pathlib

import core

T = json.loads((pathlib.Path(__file__).resolve().parent / "tokens.json").read_text())
COLOR, TYPE, SPACE = T["color"], T["type"], T["space"]
SAFE, CORNER, HEIGHT = T["layout"]["safe-margin"], T["radius"]["card"], 1080
LIST, ROW, NUMBER = 640, 96, 104  # the list's width, a row's height, the numbers' column
EM = 1.21  # an ASS size is Inter's line, not its em


def box(x, y, w, h, color, seen=1.0, corner=CORNER):
    return ("box", x, y, w, h, color, seen, corner)


def text(x, y, words, role="body", color="text", align=4, weight=400, clip=None, size=None):
    """One line at x, y; align as on a number pad (4 left, 5 middle, 6 right); cut off at clip."""
    return ("text", x, y, words.replace("\n", " "), size or TYPE[role], color, align, weight, clip)


def ass(shapes):
    """For mpv."""
    def color(name, seen=1.0):
        r, g, b = (COLOR[name][i:i + 2] for i in (1, 3, 5))
        return f"\\1c&H{b}{g}{r}&\\1a&H{round((1 - seen) * 255):02X}&"
    out = []
    for kind, x, y, *rest in shapes:
        if kind == "box":
            w, h, ink, seen, c = rest
            out.append(f"{{\\an7\\pos({x:.0f},{y:.0f})\\bord0\\shad0{color(ink, seen)}\\p1}}"
                       f"m {c} 0 l {w - c} 0 b {w} 0 {w} 0 {w} {c} l {w} {h - c} b {w} {h} {w} {h} {w - c} {h} "
                       f"l {c} {h} b 0 {h} 0 {h} 0 {h - c} l 0 {c} b 0 0 0 0 {c} 0")
        else:
            words, size, ink, align, weight, clip = rest
            words = words.replace("\\", "").replace("{", "(").replace("}", ")")
            cut = f"\\clip({x:.0f},0,{clip:.0f},{HEIGHT})" if clip else ""
            out.append(f"{{\\an{align}\\pos({x:.0f},{y:.0f})\\bord0\\shad0\\q2\\fnInter\\b{weight}"
                       f"\\fs{size * EM:.0f}{color(ink)}{cut}}}{words}")
    return "\n".join(out)


def svg(shapes, width):
    """For a page."""
    out = []
    for kind, x, y, *rest in shapes:
        if kind == "box":
            w, h, ink, seen, c = rest
            out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{c}" '
                       f'fill="{COLOR[ink]}" fill-opacity="{seen}"/>')
        else:
            words, size, ink, align, weight, clip = rest
            at = {4: "start", 5: "middle", 6: "end"}[align]
            line = (f'<text x="{0 if clip else x:.0f}" y="{y:.0f}" font-size="{size}" font-weight="{weight}" '
                    f'fill="{COLOR[ink]}" text-anchor="{at}" dominant-baseline="central">{html.escape(words)}</text>')
            out.append(f'<svg x="{x:.0f}" width="{clip - x:.0f}" height="{HEIGHT}">{line}</svg>' if clip else line)
    if not out:
        return ""
    return f'<svg viewBox="0 0 {width} {HEIGHT}" width="100%" height="100%" font-family="Inter">{"".join(out)}</svg>'


def quality(height):
    return "" if not height else "4K" if height >= 2000 else "Full HD" if height >= 1080 else "HD" if height >= 720 else "SD"


def draw(view, width, clock, height=0, note=""):
    """The ASS events for a view on a screen width x 1080."""
    out = []
    if view.lost and not view.rows:
        out += [box(0, 0, width, HEIGHT, "bg", 0.85, 0),
                text(width / 2, 500, f"{view.channel.name} is not answering", "display", align=5, weight=300),
                text(width / 2, 580, "Trying again. Up and Down change the channel.", color="text-muted", align=5)]
    if view.rows:
        left = -LIST * (1 - view.slide)
        out += [box(left, 0, LIST, HEIGHT, "bg", 0.88, 0),
                text(left + SAFE, SAFE + 40, "Channels", "title", weight=300),
                text(left + LIST - SAFE, SAFE + 40, clock, "title", "text-muted", 6, 300)]
        y = HEIGHT - SAFE - core.Tv.ROWS * ROW
        for channel, lit in view.rows:
            ink = "bg" if lit else "text"
            if lit:
                out.append(box(left + SAFE / 2, y, LIST - SAFE, ROW, "text"))
            out += [text(left + SAFE + 40, y + ROW / 2, str(channel.number), "body", ink if lit else "text-muted", 5),
                    text(left + SAFE + NUMBER, y + ROW / 2, channel.name, "title" if lit else "body", ink,
                         clip=max(1, left + LIST - SAFE), weight=400 if lit else 300)]
            y += ROW
    elif view.banner and not view.lost:
        w, h, y = 960, 144, HEIGHT - SAFE - 144
        out += [box(SAFE, y, w, h, "bg", 0.88),
                text(SAFE + 80, y + h / 2, str(view.channel.number), "display", align=5, weight=300),
                text(SAFE + 160, y + h / 2, view.channel.name, "title", clip=SAFE + w - 310, weight=400),
                text(SAFE + w - SPACE["xl"], y + h / 2 - 20, clock, "title", align=6, weight=300),
                text(SAFE + w - SPACE["xl"], y + h / 2 + 28, quality(height), "label", "text-muted", 6)]
    if view.typed:
        out += [box(width - SAFE - 240, SAFE, 240, 144, "bg", 0.88),
                text(width - SAFE - 120, SAFE + 72, view.typed, size=96, align=5, weight=300)]
    if note:
        out += [box(SAFE, SAFE, width - 2 * SAFE, 88, "bg", 0.88),
                text(SAFE + SPACE["xl"], SAFE + 44, note, "body", "warning", clip=width - SAFE - SPACE["xl"])]
    return out
