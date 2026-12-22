"""Connects: a controller's evdev events → the menu's verbs.

Pure: pads.py reads the device and passes each button and axis here, with
the time. The layout is the kernel's for gamepads (docs.kernel.org/input/
gamepad.html), which xpad, hid-playstation, hid-nintendo and 8BitDo pads in
X mode follow:

    A (south)        choose          D-pad, left stick   move (held: repeats)
    B (east)         back            right stick         page / category
    X, Y, Start      options         LB, RB              category
    Select           home            LT, RT              page
    Guide, held 1 s  the menu up or away (GUIDE: always, the menu in front or not;
                     a tap is the app's, Steam's overlay)

X and Y both open the options: xpad reports an Xbox pad's X as BTN_NORTH and
hid-playstation the triangle, so the code says nothing about where it is.
A stick or trigger counts past ON and lets go under OFF, so it never flickers.
"""

from dataclasses import dataclass, field

from hostd_shell import input as inp

GUIDE = "guide"

# linux/input-event-codes.h
EV_KEY, EV_ABS = 0x01, 0x03
BTN_SOUTH, BTN_EAST, BTN_NORTH, BTN_WEST = 0x130, 0x131, 0x133, 0x134
BTN_TL, BTN_TR, BTN_TL2, BTN_TR2 = 0x136, 0x137, 0x138, 0x139
BTN_SELECT, BTN_START, BTN_MODE = 0x13A, 0x13B, 0x13C
BTN_DPAD_UP, BTN_DPAD_DOWN, BTN_DPAD_LEFT, BTN_DPAD_RIGHT = 0x220, 0x221, 0x222, 0x223
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05
ABS_HAT0X, ABS_HAT0Y = 0x10, 0x11

BUTTONS = {
    BTN_SOUTH: inp.ACTIVATE, BTN_EAST: inp.BACK, BTN_NORTH: inp.ACTIONS, BTN_WEST: inp.ACTIONS,
    BTN_START: inp.ACTIONS, BTN_SELECT: inp.HOME, BTN_TL: inp.PREV_TAB, BTN_TR: inp.NEXT_TAB,
}
# Held, these repeat: a direction from the D-pad's buttons, a hat, a stick or a trigger.
HELD = {BTN_DPAD_UP: inp.UP, BTN_DPAD_DOWN: inp.DOWN, BTN_DPAD_LEFT: inp.LEFT, BTN_DPAD_RIGHT: inp.RIGHT,
        BTN_TL2: inp.PAGE_UP, BTN_TR2: inp.PAGE_DOWN}
# An axis: the verb at its low end and at its high end (None: that end does nothing).
AXES = {
    ABS_HAT0X: (inp.LEFT, inp.RIGHT), ABS_HAT0Y: (inp.UP, inp.DOWN),
    ABS_X: (inp.LEFT, inp.RIGHT), ABS_Y: (inp.UP, inp.DOWN),
    ABS_RX: (inp.PREV_TAB, inp.NEXT_TAB), ABS_RY: (inp.PAGE_UP, inp.PAGE_DOWN),
    ABS_Z: (None, inp.PAGE_UP), ABS_RZ: (None, inp.PAGE_DOWN),
}
TRIGGERS = (ABS_Z, ABS_RZ)  # from 0 (let go) to 1; the rest from -1 to 1
REPEATING = (inp.UP, inp.DOWN, inp.LEFT, inp.RIGHT, inp.PAGE_UP, inp.PAGE_DOWN)
ON, OFF = 0.6, 0.4
FIRST, EVERY = 0.4, 0.09  # seconds: held, a direction repeats after FIRST, then every EVERY
HOLD = 1.0  # seconds Guide is held before it is the menu's


def normalize(code, value, lo, hi):
    """An axis's raw value from the device's range: -1..1 (a trigger 0..1)."""
    if hi <= lo:
        return 0.0
    if code in TRIGGERS:
        return (value - lo) / (hi - lo)
    return (2 * (value - lo) / (hi - lo)) - 1


@dataclass
class Pad:
    """One controller's state: what is held, and when the held direction
    repeats next."""

    held: dict = field(default_factory=dict)  # verb → the sources holding it (a code, or (code, end))
    repeat: str | None = None
    due: float = 0.0
    guide_at: float | None = None  # Guide is down, and will be the menu's at this time

    def button(self, code, pressed, now):
        """A button down or up: the verbs it makes."""
        if code == BTN_MODE:
            self.guide_at = now + HOLD if pressed else None
            return []
        if code in HELD:
            return self._hold(HELD[code], code, pressed, now)
        verb = BUTTONS.get(code)
        return [verb] if verb and pressed else []

    def axis(self, code, value, now):
        """An axis moved (normalized: see normalize). Hats are -1, 0 or 1."""
        ends = AXES.get(code)
        if ends is None:
            return []
        out = []
        for end, verb in zip((-1, 1), ends, strict=True):
            if verb is None:
                continue
            on = (code, end) in self.held.get(verb, ())
            reach = value * end
            if not on and reach > ON:
                out += self._hold(verb, (code, end), True, now)
            elif on and reach < OFF:
                out += self._hold(verb, (code, end), False, now)
        return out

    def tick(self, now):
        """What is due by now: Guide held long enough, a held direction's repeat."""
        out = []
        if self.guide_at is not None and now >= self.guide_at:
            self.guide_at = None  # once per hold
            out.append(GUIDE)
        if self.repeat is not None and now >= self.due:
            self.due = max(self.due, now) + EVERY
            out.append(self.repeat)
        return out

    def next_due(self):
        """When tick has something next, or None."""
        due = [t for t in (self.guide_at, self.due if self.repeat is not None else None) if t is not None]
        return min(due) if due else None

    def _hold(self, verb, source, pressed, now):
        sources = self.held.setdefault(verb, set())
        was = bool(sources)
        (sources.add if pressed else sources.discard)(source)
        if pressed and not was:
            if verb in REPEATING:
                self.repeat, self.due = verb, now + FIRST
            return [verb]
        if not pressed and was and not sources and self.repeat == verb:
            self.repeat = None
        return []
