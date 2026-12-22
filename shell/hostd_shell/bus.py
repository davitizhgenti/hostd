"""The shell on the session bus (Gio, on Qt's GLib main loop).

- org.freedesktop.Notifications: every app's notifications, and hostd's own
  (internal/notify), drawn by the shell.
- org.hostd.Shell: ToggleMenu (Super, through `hostd-shell menu`), ShowMenu
  and HideMenu.
"""

from gi.repository import Gio, GLib

from hostd_shell import notices

NOTIFY_NAME = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
SHELL_NAME = "org.hostd.Shell"
SHELL_PATH = "/org/hostd/Shell"

NOTIFY_XML = """
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="GetCapabilities"><arg direction="out" type="as"/></method>
    <method name="Notify">
      <arg direction="in" type="s"/><arg direction="in" type="u"/><arg direction="in" type="s"/>
      <arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="as"/>
      <arg direction="in" type="a{sv}"/><arg direction="in" type="i"/>
      <arg direction="out" type="u"/>
    </method>
    <method name="CloseNotification"><arg direction="in" type="u"/></method>
    <method name="GetServerInformation">
      <arg direction="out" type="s"/><arg direction="out" type="s"/>
      <arg direction="out" type="s"/><arg direction="out" type="s"/>
    </method>
    <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
    <signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
  </interface>
</node>
"""

SHELL_XML = """
<node>
  <interface name="org.hostd.Shell">
    <method name="ToggleMenu"/>
    <method name="ShowMenu"/>
    <method name="HideMenu"/>
  </interface>
</node>
"""


class Bus:
    def __init__(self, shell, on_lost=None):
        self.shell = shell
        self.on_lost = on_lost
        self.conn = None
        shell.noticeClosed.connect(self._closed)
        Gio.bus_own_name(Gio.BusType.SESSION, NOTIFY_NAME,
                         Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
                         self._acquired_bus, None, self._lost)
        Gio.bus_own_name(Gio.BusType.SESSION, SHELL_NAME, Gio.BusNameOwnerFlags.REPLACE,
                         None, None, self._lost)

    def _acquired_bus(self, conn, _name):
        self.conn = conn
        conn.register_object(NOTIFY_PATH, Gio.DBusNodeInfo.new_for_xml(NOTIFY_XML).interfaces[0], self._notify_call, None, None)
        conn.register_object(SHELL_PATH, Gio.DBusNodeInfo.new_for_xml(SHELL_XML).interfaces[0], self._shell_call, None, None)

    def _lost(self, _conn, name):
        if self.on_lost:
            self.on_lost(name)

    # --- notifications ---

    def _notify_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        if method == "GetCapabilities":
            invocation.return_value(GLib.Variant("(as)", (["body"],)))
        elif method == "GetServerInformation":
            invocation.return_value(GLib.Variant("(ssss)", ("hostd", "hostd", "2", "1.2")))
        elif method == "Notify":
            app, replaces, _icon, summary, body, _actions, hints, timeout = params.unpack()
            nid = self.shell.notify(app, summary, body, replaces, notices.urgency_of(hints), timeout)
            invocation.return_value(GLib.Variant("(u)", (nid,)))
        elif method == "CloseNotification":
            (nid,) = params.unpack()
            self.shell.close_notice(nid)
            invocation.return_value(None)

    def _closed(self, nid, reason):
        if self.conn is not None:
            self.conn.emit_signal(None, NOTIFY_PATH, NOTIFY_NAME, "NotificationClosed", GLib.Variant("(uu)", (nid, reason)))

    # --- the menu ---

    def _shell_call(self, _conn, _sender, _path, _iface, method, _params, invocation):
        {"ToggleMenu": self.shell.toggleMenu, "ShowMenu": self.shell.showMenu,
         "HideMenu": self.shell.hideMenu}[method]()
        invocation.return_value(None)


def toggle_menu():
    """`hostd-shell menu` (Super): the menu up if it is hidden, away if it is
    up. Returns the exit code."""
    try:
        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        conn.call_sync(SHELL_NAME, SHELL_PATH, SHELL_NAME, "ToggleMenu", None, None,
                       Gio.DBusCallFlags.NO_AUTO_START, 5000, None)
    except GLib.Error as e:
        print(f"hostd-shell menu: the shell is not running ({e.message}); systemctl --user start hostd-shell")
        return 1
    return 0
