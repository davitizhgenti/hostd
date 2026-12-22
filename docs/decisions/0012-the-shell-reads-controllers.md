# 0012: The shell reads controllers itself

**Context.** `plan.md` left controllers to input-remapper: it maps the pad to
keys and the shell handles keys only. On the TV that did not work. The package
ships no preset, sway does not run the XDG autostart that loads one, and
libinput ignores joysticks, so without it the menu never sees a button. With
it, the pad is grabbed all the time: games get arrow keys, or two pads (the
real one forwarded and the remapper's), and its virtual pad is known to stay
behind after a preset stops.

**Decision.** The shell reads pads with python-evdev (Debian's `python3-evdev`),
without grabbing them, and posts the keys the menu already knows (arrows,
Return, Escape, Menu, Delete) to the menu window. Guide always toggles the menu;
every other button is ignored unless the menu is in front. A game therefore
sees its pad untouched, and the menu reacts to it only while it is up (Plasma
Bigscreen's rule). Pads reach the seat's user through systemd's `uaccess`
tag: no group, no udev rule, no uinput.

**Cost.** About 150 lines of Python in the shell (`pads.py`, `core/pad.py`),
which `plan.md` had cut. The mapping uses the kernel's gamepad layout
(BTN_SOUTH, BTN_MODE, ABS_HAT0X...), right for Xbox, PlayStation and 8BitDo
pads in X mode; a pad with odd codes needs SDL's mapping database, which this
does not have. While the menu is up over a game, the game also sees the
presses (as it did not in v1, which grabbed): the menu is a pause, not a lock.
