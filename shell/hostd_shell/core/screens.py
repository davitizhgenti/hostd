"""Which screen the shell draws on: the TV. A laptop's own panel (eDP, LVDS,
DSI) only when nothing else is connected; with the TV in, the panel shows a
mirror of it (wl-mirror, started by kanshi: README, Screens)."""

INTERNAL = ("eDP", "LVDS", "DSI")


def tv(names):
    """The screen to draw on, by output name (sway's: "HDMI-A-1"), or None."""
    outside = [n for n in names if not n.startswith(INTERNAL)]
    return (outside or list(names) or [None])[0]
