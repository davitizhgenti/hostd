"""What the menu always shows of the machine: which services are squares in
the strip (and how many a line holds before "+N"), and the connection by the
clock. Pure."""

from hostd_shell import views

MAX = 6  # squares per line (Place.stripMax is the same number: a test holds them equal)
STATES = ("starting", "running", "stopping", "failed")


def services(instances, apps):
    """[{id, name, state, tone}] of the background apps that are up, coming
    up or have failed (a stopped one has no square), failed first, then in
    the apps' order."""
    live, last = {}, {}
    for inst in instances or []:
        app = inst.get("app") or ""
        if inst.get("state") in views.LIVE:
            live.setdefault(app, inst)
        else:
            last[app] = inst
    out = []
    for a in apps or []:
        if a.get("surface") != "background" or a.get("id") == views.MENU_ID:
            continue
        inst = live.get(a["id"])
        state = (inst.get("state") or "running") if inst else ("failed" if last.get(a["id"], {}).get("state") == "failed" else "")
        if state in STATES:
            out.append({"id": a["id"], "name": a.get("name") or a["id"], "state": state, "tone": views.TONES.get(state, "")})
    return sorted(out, key=lambda s: s["state"] != "failed")


def capped(items, limit=MAX):
    """(the first `limit` items, how many more there are). A line that
    overflows gives its last place to the count, so it never holds more
    than `limit` squares and a count."""
    items = list(items)
    if len(items) <= limit:
        return items, 0
    return items[:limit - 1], len(items) - (limit - 1)


def connection(network):
    """{icon, text, off} for the sign by the clock; {} when hostd cannot say."""
    if not network:
        return {}
    name, icon = views.LINKS.get(network.get("link"), ("Not connected", "unplug"))
    if network.get("internet") is not False:
        # Not known yet: only the link is told, and no link is no news while hostd is still looking.
        return {"icon": icon, "text": name, "off": False} if network.get("link") in views.LINKS else {}
    return {"icon": icon, "text": "No internet" if network.get("link") in views.LINKS else name, "off": True}


def connection_notice(before, after):
    """(summary, body) when the internet went away or came back; None when
    neither happened, or it is the first thing known."""
    was, now = ((n or {}).get("internet") for n in (before, after))
    if was is None or now is None or was == now:
        return None
    name = views.LINKS.get(after.get("link"), ("",))[0]
    if now:
        return ("Internet is back", f"Connected by {name}" if name else "")
    return ("No internet", f"{name} is connected, but nothing answers" if name else "No cable and no Wi-Fi is connected")
