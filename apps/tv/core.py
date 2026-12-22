"""Connects: a remote's keys → what a television does: the channel, its number
as it is typed, the one before, the list, the banner.

Pure: tv.py plays and draws, and time comes in as an argument (seconds)."""

import re
import tomllib
from dataclasses import dataclass, field

BANNER, TYPING, SLIDE, SLOW = 3.0, 1.5, 0.16, 8.0  # seconds: the banner; a number's digits; the list sliding in; "not answering"
PLAYLIST_FROM = 100  # the owner's playlist's first number

# What a key is called by mpv, and by a browser (a web channel) → what it does.
KEYS = {
    "up": ("UP", "PGUP", "CHANNEL_UP", "GAMEPAD_DPAD_UP", "GAMEPAD_RIGHT_SHOULDER", "ArrowUp", "PageUp"),
    "down": ("DOWN", "PGDWN", "CHANNEL_DOWN", "GAMEPAD_DPAD_DOWN", "GAMEPAD_LEFT_SHOULDER", "ArrowDown", "PageDown"),
    "ok": ("ENTER", "KP_ENTER", "SPACE", "GAMEPAD_ACTION_DOWN", "Enter", "Space", "NumpadEnter"),
    "back": ("ESC", "BS", "GO_BACK", "GAMEPAD_ACTION_RIGHT", "Escape", "Backspace", "BrowserBack"),
    "info": ("MENU", "TAB", "i", "GAMEPAD_ACTION_UP", "GAMEPAD_START", "ContextMenu", "Tab", "KeyI"),
    **{str(n): (str(n), f"KP{n}", f"Digit{n}", f"Numpad{n}") for n in range(10)},
}
VERBS = {key: verb for verb, keys in KEYS.items() for key in keys}


@dataclass(frozen=True)
class Channel:
    number: int
    name: str
    url: str
    web: bool = False  # a page to open, not a stream


class Problem(Exception):
    """The channel file cannot be used; says why."""


def channels(text):
    """(channels by number, the playlist's address or "") from channels.toml."""
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise Problem(f"channels.toml: {e}") from e
    out = {}
    for c in doc.get("channel", []):
        number, name = c.get("number"), c.get("name")
        url = c.get("web") or c.get("stream")
        if not isinstance(number, int) or not 0 < number < 1000 or not name or not str(url).startswith(("http://", "https://")):
            raise Problem(f"channels.toml: a channel needs a number (1 to 999), a name, and a stream or web address: {c}")
        if number in out:
            raise Problem(f"channels.toml: two channels have number {number}")
        out[number] = Channel(number, str(name), url, "web" in c)
    return sorted(out.values(), key=lambda c: c.number), str(doc.get("playlist", ""))


def playlist(text, start=PLAYLIST_FROM):
    """The channels of an M3U playlist, numbered from start."""
    out, name = [], ""
    for line in (x.strip() for x in text.splitlines()):
        if line.startswith("#EXTINF"):
            name = re.sub(r'^#EXTINF:[^,"]*(?:"[^"]*"[^,"]*)*,', "", line).strip()
        elif line.startswith(("http://", "https://")) and start + len(out) < 1000:
            out.append(Channel(start + len(out), name or line, line))
            name = ""
    return out


@dataclass
class View:
    """What is over the picture now."""
    typed: str = ""
    banner: bool = False
    lost: bool = False
    channel: Channel | None = None
    rows: list = field(default_factory=list)  # (channel, lit)
    slide: float = 1.0


class Tv:
    ROWS = 9

    def __init__(self, listed, last=None):
        if not listed:
            raise Problem("There are no channels")
        self.listed: list[Channel] = listed
        self.current = next((c for c in listed if c.number == last), None) or next(
            (c for c in listed if not c.web), listed[0])
        self.previous: Channel | None = None
        self.typed, self.typed_at = "", 0.0
        self.cursor: int | None = None  # the list's lit row, while it is open
        self.opened, self.top = 0.0, 0
        self.shown = self.asked = 0.0  # when the banner was shown, and the channel asked for
        self.playing = False

    # --- what happens; each says whether another channel is to be tuned to ---

    def tune(self, channel, now):
        self.typed = ""
        self.shown = now
        if channel == self.current:
            return False
        self.previous, self.current = self.current, channel
        self.asked, self.playing = now, False
        return True

    def key(self, name, now):
        verb = VERBS.get(name)
        if verb is None:
            return False
        if verb.isdigit():
            self.cursor = None
            self.typed, self.typed_at = (self.typed + verb)[-3:].lstrip("0"), now
            return self._typed(now) if len(self.typed) == 3 else False
        if self.cursor is not None:
            return self._list(self.cursor, verb, now)
        if verb == "ok":
            if self.typed:
                return self._typed(now)
            lit = self.listed.index(self.current)
            self.cursor, self.opened, self.top = lit, now, self._scrolled(lit - self.ROWS // 2)
        elif verb == "back":
            if self.typed:
                self.typed = ""
            elif self.previous:
                return self.tune(self.previous, now)
        elif verb == "info":
            self.shown = now
        else:  # up and down
            i = self.listed.index(self.current) + (1 if verb == "up" else -1)
            return self.tune(self.listed[i % len(self.listed)], now)
        return False

    def _list(self, cursor, verb, now):
        if verb in ("up", "down"):
            self.cursor = lit = (cursor + (1 if verb == "down" else -1)) % len(self.listed)
            self.top = self._scrolled(min(max(self.top, lit - self.ROWS + 1), lit))
            return False
        lit, self.cursor = self.listed[cursor], None
        return self.tune(lit, now) if verb == "ok" else False

    def _scrolled(self, top):
        return max(0, min(top, len(self.listed) - self.ROWS))

    def _typed(self, now):
        """The number typed, or the nearest there is."""
        number = int(self.typed or 0)
        self.typed = ""
        return self.tune(min(self.listed, key=lambda c: abs(c.number - number)), now) if number else False

    def tick(self, now):
        """A number's digits are complete once no more come."""
        return self._typed(now) if self.typed and now - self.typed_at >= TYPING else False

    def started(self, now):
        """The channel's picture is there: its banner counts from here."""
        if not self.playing:
            self.playing, self.shown = True, now

    def ended(self):
        self.playing = False

    # --- what to show ---

    def view(self, now):
        v = View(typed=self.typed, channel=self.current)
        v.lost = not self.playing and now - self.asked > SLOW
        v.banner = not self.typed and self.cursor is None and (now - self.shown < BANNER or not self.playing)
        if self.cursor is not None:
            v.rows = [(c, i == self.cursor) for i, c in enumerate(self.listed)][self.top:self.top + self.ROWS]
            v.slide = min(1.0, (now - self.opened) / SLIDE)
        return v
