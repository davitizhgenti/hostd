"""The connection by the clock, and the status strip at the top left: the services that are up, a square
each in the state's colour, capped with a "+N". What it shows is
core.status; this keeps the latest answers and tells QML when it changes."""

from PySide6.QtCore import Property, QObject, Signal
from PySide6.QtQml import QmlElement, QmlUncreatable

from hostd_shell.core import status
from hostd_shell.ui import QML_IMPORT_MAJOR_VERSION, QML_IMPORT_NAME  # noqa: F401 - read by @QmlElement


@QmlElement
@QmlUncreatable("The shell makes it.")
class Strip(QObject):
    servicesChanged = Signal()
    connectionChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._instances, self._apps = [], []
        self._services, self._services_more = [], 0
        self._network = {}

    # --- from hostd ---

    def set_instances(self, instances):
        self._instances = instances or []
        self._services_now()

    def set_apps(self, items):
        self._apps = [it["spec"] for it in items or [] if isinstance(it, dict) and it.get("spec")]
        self._services_now()

    def set_network(self, network):
        """What to say about it: status.connection_notice."""
        said = status.connection_notice(self._network, network)
        self._network = network or {}
        self.connectionChanged.emit()
        return said

    def _services_now(self):
        shown, more = status.capped(status.services(self._instances, self._apps))
        if (shown, more) != (self._services, self._services_more):
            self._services, self._services_more = shown, more
            self.servicesChanged.emit()

    # --- for QML ---

    @Property("QVariantMap", notify=connectionChanged)
    def connection(self):
        return status.connection(self._network)

    @Property("QVariantList", notify=servicesChanged)
    def services(self):
        return self._services

    @Property(int, notify=servicesChanged)
    def servicesMore(self):  # noqa: N802
        return self._services_more

    @Property(int, constant=True)
    def maxSquares(self):  # noqa: N802
        return status.MAX
