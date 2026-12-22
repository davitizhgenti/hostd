"""Connects: the controllers in /dev/input (python-evdev) → the menu (core/pad.py
turns their events into verbs).

Read, never grabbed: a game sees its pad all the time. Guide brings the menu
up or puts it away; the other buttons count only while the menu is in front
(Menu.pad). A pad reaches the seat's user by systemd's uaccess tag, so no
group or udev rule is needed (docs/decisions/0012). Pads come and go: the
folder is watched, and a pad that cannot be read any more is dropped.
"""

import contextlib
import os
import sys
import time

from PySide6.QtCore import QFileSystemWatcher, QObject, QSocketNotifier, QTimer

from hostd_shell.core import pad

INPUT = "/dev/input"
BUS_VIRTUAL = 0x06
RESCAN_MS = 1000  # a new node gets its permission from udev a moment after it appears


def is_pad(device):
    """A real gamepad: its buttons start at BTN_SOUTH (BTN_GAMEPAD). Not a
    virtual one (Steam's, made from a pad already read here)."""
    import evdev
    if device.info.bustype == BUS_VIRTUAL or not device.phys:
        return False
    return pad.BTN_SOUTH in device.capabilities().get(evdev.ecodes.EV_KEY, [])


class Pads(QObject):
    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.open = {}  # path → (device, notifier, Pad, {abs code: (min, max)})
        self.running = False  # started: a pad that comes now was plugged in
        self.refused = set()  # paths that could not be opened (said once)
        self.timer = QTimer(self, singleShot=True, timeout=self._tick)
        self.watcher = QFileSystemWatcher([INPUT], self)
        self.watcher.directoryChanged.connect(self._changed)

    def start(self):
        self.scan()
        self.running = True

    def welcome(self, name, on):
        """Says on the screen that a pad came or went."""
        if self.running:
            self.shell.notify("Controllers", f"{name} {'connected' if on else 'disconnected'}", "", 0, 1, 4000)

    def _changed(self, _path):
        self.scan()
        QTimer.singleShot(RESCAN_MS, self.scan)

    def scan(self):
        import evdev
        for path in evdev.list_devices():
            if path in self.open:
                continue
            try:
                device = evdev.InputDevice(path)
            except OSError as e:
                if path not in self.refused and not isinstance(e, FileNotFoundError):
                    self.refused.add(path)
                    print(f"hostd-shell: cannot read {path}: {e}", file=sys.stderr)
                continue
            self.refused.discard(path)
            if not is_pad(device):
                device.close()
                continue
            ranges = {code: (info.min, info.max) for code, info in device.capabilities().get(evdev.ecodes.EV_ABS, [])}
            self.add(path, device, ranges)
            print(f"hostd-shell: controller {device.name} ({path})", file=sys.stderr)
            self.welcome(device.name, True)

    def add(self, path, device, ranges):
        """Reads device (an evdev InputDevice, or anything with fd and read()) from now on."""
        notifier = QSocketNotifier(device.fd, QSocketNotifier.Type.Read, self)
        notifier.activated.connect(lambda _fd, _kind, p=path: self._read(p))  # Qt passes (descriptor, kind)
        self.open[path] = (device, notifier, pad.Pad(), ranges)

    def _read(self, path):
        device, _notifier, state, ranges = self.open[path]
        now = time.monotonic()
        try:
            events = list(device.read())
        except BlockingIOError:
            return
        except OSError:  # unplugged
            self._drop(path)
            return
        for ev in events:
            if ev.type == pad.EV_KEY and ev.value in (0, 1):  # 2: the kernel's own repeat
                self._act(state.button(ev.code, ev.value == 1, now))
            elif ev.type == pad.EV_ABS:
                lo, hi = ranges.get(ev.code, (-1, 1))
                value = ev.value if ev.code in (pad.ABS_HAT0X, pad.ABS_HAT0Y) else pad.normalize(ev.code, ev.value, lo, hi)
                self._act(state.axis(ev.code, value, now))
        self._schedule()

    def _drop(self, path):
        device, notifier, _state, _ranges = self.open.pop(path)
        self.welcome(device.name, False)
        notifier.setEnabled(False)
        notifier.deleteLater()
        with contextlib.suppress(OSError):
            device.close()
        self._schedule()

    def _act(self, verbs):
        for verb in verbs:
            if verb == pad.GUIDE:
                self.shell.toggleMenu()
            else:
                self.shell.menu.pad(verb)

    def _tick(self):
        now = time.monotonic()
        for _device, _notifier, state, _ranges in list(self.open.values()):
            self._act(state.tick(now))
        self._schedule()

    def _schedule(self):
        due = [d for _dev, _n, state, _r in self.open.values() if (d := state.next_due()) is not None]
        if not due:
            self.timer.stop()
            return
        self.timer.start(max(0, int((min(due) - time.monotonic()) * 1000)))


def start(shell, parent):
    """Reads the controllers, or says why not (python3-evdev missing, or no
    /dev/input: a container) and goes on without them."""
    try:
        import evdev  # noqa: F401
    except ImportError:
        print("hostd-shell: no controllers: python3-evdev is missing", file=sys.stderr)
        return None
    if not os.path.isdir(INPUT):
        return None
    pads = Pads(shell, parent)
    pads.start()
    return pads
