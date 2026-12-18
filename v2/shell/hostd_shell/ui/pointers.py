"""The mouse's pointer, for QML. The logic is core.pointers.Mouse; this owns
the clocks (moves are applied at most every few milliseconds, and the
pointer fades) and says what changed through signals of their own."""

import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtQml import QmlElement, QmlUncreatable

from hostd_shell.core import pointers as core
from hostd_shell.ui import QML_IMPORT_MAJOR_VERSION, QML_IMPORT_NAME  # noqa: F401 - read by @QmlElement

POINTER_MS = 3000  # the pointer fades after this long without moving
MOUSE_MS = 8  # moves are applied at most this often (a gaming mouse sends a thousand a second)


@QmlElement
@QmlUncreatable("The shell makes it.")
class Pointers(QObject):
    pointerChanged = Signal()  # the pointer moved, showed, went, or changed its look
    hoversChanged = Signal()  # the row under it

    def __init__(self, parent=None, mouse_ms=MOUSE_MS, pointer_ms=POINTER_MS, clock=time.monotonic):
        super().__init__(parent)
        self.core = core.Mouse()
        self.mouse_ms, self.clock = mouse_ms, clock  # mouse_ms 0: every move is applied at once (the tests)
        self._hovers = []
        self._mouse_timer = QTimer(self, singleShot=True, timeout=self._apply_mouse)
        self._fade = QTimer(self, singleShot=True, interval=pointer_ms, timeout=self.hide_mouse)

    @Property("QVariantMap", notify=pointerChanged)
    def pointer(self):
        return dict(self.core.state)

    @Property("QVariantList", notify=hoversChanged)
    def hovers(self):
        return self.core.hovers()

    @Slot(float, float, int, int)
    def mouseAt(self, x, y, width, height):  # noqa: N802 - called from QML
        """The mouse moved to x, y in a window of width x height."""
        changed, wait = self.core.moved(x, y, width, height, self.clock(), self.mouse_ms / 1000)
        self._tell(changed)
        if changed:
            self._fade.start()
        if wait is not None and not self._mouse_timer.isActive():
            self._mouse_timer.start(max(1, int(wait * 1000)))

    def _apply_mouse(self):
        self._tell(self.core.apply(self.clock()))
        self._fade.start()

    @Slot(int)
    def hover(self, row):
        """The mouse is over row `row` of the list (-1: over none)."""
        self._tell(self.core.hover(row))

    @Slot(bool)
    def mouseDown(self, down):  # noqa: N802 - called from QML
        self._tell(self.core.down(down))

    @Slot()
    def hide_mouse(self):
        self._fade.stop()
        self._tell(self.core.hide())

    def reset_mouse(self):
        self.core.reset()

    def mouse_hover(self):
        return self.core.state["hover"]

    def _tell(self, changed):
        if not changed:
            return
        self.pointerChanged.emit()
        hovers = self.core.hovers()
        if hovers != self._hovers:
            self._hovers = hovers
            self.hoversChanged.emit()
