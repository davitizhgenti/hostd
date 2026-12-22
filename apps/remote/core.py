"""Connects: what the page sends → input events; and who may send it.

Pure: no sockets, no devices, and time comes in as an argument (server.py
does the rest). An event is ("KEY", name, 0 or 1), ("REL", name, amount) or
("TEXT", characters no US key types, for wtype)."""

import hashlib
import hmac
import ipaddress
import re
import secrets
from urllib.parse import urlsplit

# KeyboardEvent.code → the kernel's key. Only these can be pressed.
KEYS = {
    **{f"Key{c}": f"KEY_{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"},
    **{f"Digit{n}": f"KEY_{n}" for n in range(10)}, **{f"Numpad{n}": f"KEY_KP{n}" for n in range(10)},
    **{f"F{n}": f"KEY_F{n}" for n in range(1, 13)},
    **{f"Arrow{d}": f"KEY_{d.upper()}" for d in ("Up", "Down", "Left", "Right")},
    "Escape": "KEY_ESC", "Enter": "KEY_ENTER", "Tab": "KEY_TAB", "Space": "KEY_SPACE", "Backspace": "KEY_BACKSPACE",
    "Delete": "KEY_DELETE", "Insert": "KEY_INSERT", "Home": "KEY_HOME", "End": "KEY_END", "PageUp": "KEY_PAGEUP",
    "PageDown": "KEY_PAGEDOWN", "CapsLock": "KEY_CAPSLOCK", "PrintScreen": "KEY_SYSRQ", "ContextMenu": "KEY_COMPOSE",
    "ShiftLeft": "KEY_LEFTSHIFT", "ShiftRight": "KEY_RIGHTSHIFT", "ControlLeft": "KEY_LEFTCTRL",
    "ControlRight": "KEY_RIGHTCTRL", "AltLeft": "KEY_LEFTALT", "AltRight": "KEY_RIGHTALT",
    "MetaLeft": "KEY_LEFTMETA", "MetaRight": "KEY_RIGHTMETA",
    "Minus": "KEY_MINUS", "Equal": "KEY_EQUAL", "BracketLeft": "KEY_LEFTBRACE", "BracketRight": "KEY_RIGHTBRACE",
    "Backslash": "KEY_BACKSLASH", "IntlBackslash": "KEY_102ND", "Semicolon": "KEY_SEMICOLON", "Quote": "KEY_APOSTROPHE",
    "Backquote": "KEY_GRAVE", "Comma": "KEY_COMMA", "Period": "KEY_DOT", "Slash": "KEY_SLASH",
    "NumpadEnter": "KEY_KPENTER", "NumpadAdd": "KEY_KPPLUS", "NumpadSubtract": "KEY_KPMINUS",
    "NumpadMultiply": "KEY_KPASTERISK", "NumpadDivide": "KEY_KPSLASH", "NumpadDecimal": "KEY_KPDOT", "NumLock": "KEY_NUMLOCK",
    "BrowserBack": "KEY_BACK", "BrowserForward": "KEY_FORWARD", "AudioVolumeUp": "KEY_VOLUMEUP",
    "AudioVolumeDown": "KEY_VOLUMEDOWN", "AudioVolumeMute": "KEY_MUTE", "MediaPlayPause": "KEY_PLAYPAUSE",
    "MediaTrackNext": "KEY_NEXTSONG", "MediaTrackPrevious": "KEY_PREVIOUSSONG",
}
BUTTONS = {"left": "BTN_LEFT", "middle": "BTN_MIDDLE", "right": "BTN_RIGHT"}
AXES = ("REL_X", "REL_Y", "REL_WHEEL", "REL_HWHEEL", "REL_WHEEL_HI_RES", "REL_HWHEEL_HI_RES")
NOTCH = 120  # a wheel's notch, in the kernel's high-resolution units

# What a US layout types (sway.conf gives the remote one): character → (key, with shift).
CHARS = {" ": ("KEY_SPACE", False), "\n": ("KEY_ENTER", False), "\t": ("KEY_TAB", False)}
CHARS |= {c.lower(): (f"KEY_{c}", False) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
CHARS |= {c: (f"KEY_{c}", True) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
_MARKS = ["Minus", "Equal", "BracketLeft", "BracketRight", "Backslash",
          "Semicolon", "Quote", "Backquote", "Comma", "Period", "Slash"]
for _plain, _shifted, _codes in (("1234567890", "!@#$%^&*()", [f"Digit{n}" for n in "1234567890"]),
                                 ("-=[]\\;'`,./", '_+{}|:"~<>?', _MARKS)):
    CHARS |= {c: (KEYS[k], False) for c, k in zip(_plain, _codes, strict=True)}
    CHARS |= {c: (KEYS[k], True) for c, k in zip(_shifted, _codes, strict=True)}
MAX_MOVE, MAX_TEXT = 5000, 500


class Hands:
    """One device's messages as events, and what it holds down."""

    def __init__(self):
        self.held = set()
        self.rest = {"REL_WHEEL": 0, "REL_HWHEEL": 0}  # high-resolution scrolling not yet a whole notch

    def events(self, message):
        """The events of a message; none for one that makes no sense."""
        kind = message.get("t") if isinstance(message, dict) else None
        if kind in ("move", "wheel"):
            x, y = (max(-MAX_MOVE, min(MAX_MOVE, v)) if isinstance(v := message.get(k), int) else 0 for k in "xy")
            if kind == "move":
                return [("REL", name, v) for name, v in (("REL_X", x), ("REL_Y", y)) if v]
            return self._wheel("REL_HWHEEL", x) + self._wheel("REL_WHEEL", -y)  # the kernel's up is positive
        if kind == "key":
            return self._press(KEYS.get(str(message.get("c"))), message.get("d"))
        if kind == "btn":
            return self._press(BUTTONS.get(str(message.get("b"))), message.get("d"))
        if kind == "text":
            return self._text(str(message.get("s", ""))[:MAX_TEXT])
        return self.release() if kind == "release" else []

    def release(self):
        """Lets go of everything: the page was left, or its device is gone."""
        out = [("KEY", name, 0) for name in sorted(self.held)]
        self.held.clear()
        return out

    def _press(self, name, down):
        if name is None or bool(down) == (name in self.held):
            return []
        (self.held.add if down else self.held.discard)(name)
        return [("KEY", name, int(bool(down)))]

    def _wheel(self, axis, amount):
        if not amount:
            return []
        self.rest[axis] += amount
        notches = int(self.rest[axis] / NOTCH)
        self.rest[axis] -= notches * NOTCH
        return [("REL", axis + "_HI_RES", amount)] + ([("REL", axis, notches)] if notches else [])

    @staticmethod
    def _text(text):
        out, other = [], ""
        for c in text:
            if c in CHARS:
                if other:
                    out.append(("TEXT", other))
                    other = ""
                name, shift = CHARS[c]
                tap = [("KEY", name, 1), ("KEY", name, 0)]
                out += [("KEY", "KEY_LEFTSHIFT", 1), *tap, ("KEY", "KEY_LEFTSHIFT", 0)] if shift else tap
            elif c.isprintable() or c == "\u200d":
                other += c
        return out + ([("TEXT", other)] if other else [])


class Pairing:
    """The devices that may connect, and how a new one becomes one: the QR
    code's key or the 4-digit code, both on the TV only, each good once and
    for five minutes. Guessing gets slower with every five wrong codes."""

    LIVES, TRIES, WAIT = 300, 5, 30

    def __init__(self, devices=None, now=0.0):
        self.devices = devices or {}  # id → {"name", "token": its SHA-256}
        self.wait, self.until = self.WAIT, 0.0
        self.renew(now)

    def renew(self, now):
        self.key, self.code = secrets.token_urlsafe(16), f"{secrets.randbelow(10000):04}"
        self.made, self.left = now, self.TRIES

    def fresh(self, now):
        """The key and code to show now."""
        if now - self.made > self.LIVES:
            self.renew(now)
        return self.key, self.code

    def attempt(self, what, name, now):
        """A new device's try: (its token or None, what to say)."""
        key, code = self.fresh(now)
        if "key" in what:
            if not hmac.compare_digest(str(what["key"]).encode(), key.encode()):
                return None, "That QR code was used or is too old. Scan it again, or enter the code."
        else:
            if now < self.until:
                return None, f"Too many wrong codes. Try again in {int(self.until - now) + 1} seconds."
            if not hmac.compare_digest(str(what.get("code")).encode(), code.encode()):
                self.left -= 1
                if self.left:
                    return None, f"That is not the code. {self.left} {'try' if self.left == 1 else 'tries'} left."
                self.until, self.wait = now + self.wait, min(self.wait * 2, 3600)
                self.renew(now)
                return None, f"Too many wrong codes. There will be a new one in {int(self.until - now)} seconds."
        self.renew(now)
        self.wait = self.WAIT
        token = secrets.token_urlsafe(32)
        self.devices[secrets.token_hex(4)] = {"name": name, "token": digest(token)}
        return token, ""

    def who(self, token):
        """The ID of the device that holds token, or None."""
        sent = digest(token or "")
        return next((i for i, d in self.devices.items() if hmac.compare_digest(d["token"], sent)), None)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def trusted(host, origin, name):
    """Whether a request comes from this page: opened by address or as this
    machine's name (not a name someone else points here), and sent by it
    (not by another site open in the same browser)."""
    try:
        bare = urlsplit("//" + (host or "")).hostname or ""
        same = origin is None or urlsplit(origin).netloc == host
    except ValueError:
        return False
    try:
        ipaddress.ip_address(bare)
    except ValueError:
        if bare not in ("localhost", name.lower(), f"{name.lower()}.local"):
            return False
    return same


def device_name(agent):
    """"iPhone, Safari" from a User-Agent."""
    def first(pairs, other):
        return next((n for pattern, n in pairs if re.search(pattern, agent or "")), other)
    system = first((("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("CrOS", "Chromebook"),
                    ("Windows", "Windows"), ("Macintosh", "Mac"), ("Linux", "Linux")), "A device")
    browser = first((("Edg", "Edge"), ("OPR", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox|FxiOS", "Firefox"),
                     ("Chrome|CriOS", "Chrome"), ("Safari", "Safari")), "")
    return f"{system}, {browser}" if browser else system
