"""The mouse's pointer: where it is, whether it shows, which row it is over.
No Qt: every change says whether it changed anything, so the screen is told
only then. Time comes in as an argument. (Controllers reach the shell as
keys, through input-remapper: they have no pointer.)"""

FRESH = {"id": "mouse", "x": 0.5, "y": 0.5, "visible": False, "down": False, "colour": "", "hover": -1}


class Mouse:
    def __init__(self):
        self.state = dict(FRESH)
        self._last = None  # where the mouse was last seen (pixels)
        self._next = None  # the latest move waiting for its turn (shares of the window)
        self._at = 0.0  # when a move was last applied

    def _set(self, **kv):
        new = {**self.state, **kv}
        if new == self.state:
            return False
        self.state = new
        return True

    def hovers(self):
        """The rows with the pointer over them: [{row, colour}] (one at most)."""
        s = self.state
        return [{"row": s["hover"], "colour": ""}] if s["visible"] and s["hover"] >= 0 else []

    def hover(self, row):
        return self._set(hover=row)

    def down(self, down):
        return self._set(down=down)

    def hide(self):
        """The pointer goes (a key is used, or it was still)."""
        return self._set(visible=False, down=False)

    def reset(self):
        """The menu opens: the first sample is where the cursor already was."""
        self._last = None

    def moved(self, x, y, width, height, now, every):
        """The mouse moved to x, y in a window of width x height, at time now
        (seconds); moves are applied at most every `every` seconds. Returns
        (changed, wait): whether it changed now, and when (seconds) to call
        apply for a move that must wait, else None."""
        if width <= 0 or height <= 0:
            return False, None
        last = self._last
        if last is None:
            self._last = (x, y)
        # The first sample after the menu opens is where the cursor already
        # was, and a hover with no movement is not the mouse moving.
        # Small steps add up: a slow hand moves a pixel at a time.
        if last is None or abs(x - last[0]) + abs(y - last[1]) < 2:
            return False, None
        self._last = (x, y)
        self._next = (x / width, y / height)
        wait = every - (now - self._at)
        if wait <= 0:
            return self.apply(now), None
        return False, max(0.001, wait)

    def apply(self, now):
        """The latest position, once for all the moves since the last."""
        if self._next is None:
            return False
        (x, y), self._next = self._next, None
        self._at = now
        return self._set(x=x, y=y, visible=True)
