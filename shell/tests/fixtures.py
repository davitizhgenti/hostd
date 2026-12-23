"""Fixed data for the shell's layout and golden tests: what hostd would
report, through a fake API (no socket, no hostd)."""

import copy
import datetime
import os

HERE = os.path.dirname(os.path.abspath(__file__))
APP_ICON = os.path.join(HERE, "fixtures", "app-icon.svg")
TILE_A = os.path.join(HERE, "fixtures", "tile-a.png")
TILE_B = os.path.join(HERE, "fixtures", "tile-b.png")
BANNER_A = os.path.join(HERE, "fixtures", "banner-a.png")
NOW = datetime.datetime(2026, 2, 14, 13, 30)  # February (gold), early afternoon
LONG = "A game with a very long title that cannot fit in the column however wide the screen is"

INSTANCES = [
    {"id": "steam", "app": "steam", "name": "Steam", "surface": "window", "state": "running"},
    {"id": "chromium", "app": "chromium", "name": "Chromium", "surface": "window", "state": "starting"},
    {"id": "homeassistant", "app": "homeassistant", "surface": "background", "state": "running"},
    {"id": "pihole", "app": "pihole", "surface": "background", "state": "failed"},
]
APPS = [
    {"id": "steam", "name": "Steam", "surface": "window", "icon": APP_ICON,
     "actions": [{"id": "bigpicture", "name": "Big Picture"}]},
    {"id": "steam-570", "name": "Dota 2", "surface": "window", "under": "steam", "folder": "Games/Steam", "tile": TILE_B},
    {"id": "chromium", "name": "Chromium", "surface": "window"},
    {"id": "dolphin", "name": "Dolphin", "surface": "window", "folder": "Games/Dolphin"},
    {"id": "kodi", "name": "Kodi", "surface": "window", "actions": [{"id": "music", "name": "Music"}]},
    {"id": "jellyfin", "name": "Jellyfin", "surface": "window"},
    {"id": "retroarch", "name": "RetroArch", "surface": "window"},
    {"id": "long", "name": LONG, "surface": "window"},
    {"id": "firefox", "name": "Firefox", "surface": "window"},
    {"id": "vlc", "name": "VLC", "surface": "window"},
    {"id": "mkw", "name": "Mario Kart Wii", "surface": "window", "folder": "Games/Dolphin/Wii",
     "requires": ["dolphin"], "tile": TILE_A, "banner": BANNER_A,
     "details": "Last played 12 February 2026 · 3.1 GB"},
    {"id": "smg", "name": "Super Mario Galaxy", "surface": "window", "folder": "Games/Dolphin/Wii",
     "requires": ["dolphin"], "tile": TILE_B},
    {"id": "steam-launcher", "name": "Steam Link", "surface": "window", "folder": "Games/Steam"},
    {"id": "homeassistant", "name": "Home Assistant", "surface": "background"},
    {"id": "syncthing", "name": "Syncthing", "surface": "background"},
    {"id": "pihole", "name": "Pi-hole", "surface": "background"},
]
# The menu file (menu.toml) of a screen with tabs: Games and Services.
MENU = ('[[tab]]\nfolder = "Games"\nicon = "gamepad-2"\nview = "tiles"\n\n'
        '[[tab]]\nfolder = "Services"\nicon = "server"\n')

# What a service that says what it is doing answers (hostd's read of its status).
STATUS = {"ok": True, "document": {"title": "Opportunities", "updated": "2026-02-14T13:30:00Z", "sections": [
    {"title": "Running now", "rows": [
        {"title": "Fetching eurodesk", "subtitle": "started 2 min ago", "badge": "running", "tone": "positive"},
        {"title": "Processing", "subtitle": "started 40 s ago", "badge": "running", "tone": "positive"}]},
    {"title": "Next runs", "rows": [
        {"title": "Process", "subtitle": "last 13:15, 12 new", "value": "in 11 min"},
        {"title": "SIROP search", "subtitle": "failed: the solver did not answer", "badge": "failed", "tone": "danger",
         "value": "in 4 min"},
        {"title": "Train", "subtitle": "last Sunday 03:00", "value": "Sunday"}]},
    {"title": "Counts", "rows": [
        {"title": "Items stored", "value": "4 812"}, {"title": "New today", "value": "37"},
        {"title": "Sources with errors", "value": "1", "tone": "warning"}]}]}}

# The remote's page (apps/remote): a picture, its QR code (here a square with a few modules).
REMOTE = {"ok": True, "document": {"title": "Remote", "image": "data:image/svg+xml;charset=utf-8,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath fill='%23fff' d='M0 0h12v12H0z'/%3E"
    "%3Cpath d='M2 2h3v3H2zM7 2h3v3H7zM2 7h3v3H2zM7 7h1v1H7zM9 9h1v1H9z'/%3E%3C/svg%3E", "sections": [
    {"title": "Scan, or open on any phone or computer", "rows": [
        {"title": "Address", "value": "192.168.1.30:8890"}, {"title": "Code", "value": "4821"}]},
    {"title": "Devices", "rows": [{"title": "iPhone, Safari", "badge": "connected", "tone": "positive"}]}]}}

AUDIO = {"available": True, "percent": 70, "muted": False, "outputs": [
    {"name": "hdmi", "description": "GP107GL HDMI", "default": True},
    {"name": "usb", "description": "USB speakers", "default": False}]}
DISPLAY = {"outputs": [{"name": "HDMI-A-1", "make": "Seiko Epson", "model": "EPSON PJ", "active": True,
                        "width": 1920, "height": 1080, "refresh": 60,
                        "modes": [{"width": 1920, "height": 1080, "refresh": 60},
                                  {"width": 1280, "height": 800, "refresh": 59.81}]}],
           "gpu_memory": {"total": 4 << 30, "used": 1 << 30}}
VERSION = {"version": "v0.2.0"}
NETWORK = {"link": "cable", "device": "eno1", "address": "192.168.1.29", "signal": None, "internet": True}
READS = {
    "/v1/instances": INSTANCES,
    "/v1/apps": [{"spec": a} for a in APPS],
    "/v1/audio": AUDIO,
    "/v1/display": DISPLAY,
    "/v1/version": VERSION,
    "/v1/network": NETWORK,
}


class FakeAPI:
    """hostd's API, answered from READS; what was sent is in .sent."""

    token = "tok"

    def __init__(self, reads=None):
        self.reads = copy.deepcopy(READS if reads is None else reads)
        self.sent = []
        self.refuse = ""  # set: every call is refused with this message (hostd's 409)

    def get(self, path):
        if path not in self.reads:
            from hostd_shell.api import APIError
            raise APIError("no such read", "not_found", 404)
        return copy.deepcopy(self.reads[path])

    def call(self, method, path, body=None):
        if method == "GET":
            return self.get(path)
        self.sent.append((method, path, body))
        if self.refuse:
            from hostd_shell.api import APIError
            raise APIError(self.refuse, "conflict", 409)
        if body and body.get("type") == "audio.volume.set":
            step = int(body["args"]["percent"])
            self.reads["/v1/audio"]["percent"] = max(0, min(150, self.reads["/v1/audio"]["percent"] + step))
        return {"status": "applied"}

    def do(self, action, args=None):
        return self.call("POST", "/v1/actions", {"type": action, "args": args or {}})
