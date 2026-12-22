# 0016: A remote in the browser

**Context.** The TV's own remote cannot reach a laptop: its HDMI port has no
CEC. A controller or a keyboard is not always at hand; a phone is. `plan.md`
sent the phone to hostd's API through Caddy with a password, which can open
apps but not move a pointer or type.

**Decision.** An optional app folder, `apps/remote`: a web page and a small
server in a Quadlet container. Each browser that connects becomes one input
device of the kernel's (uinput: mouse and keyboard) for as long as it is
connected, so sway, the menu, the apps and hostd see a device plugged in and
need to know nothing else. The package gives the seat's user `/dev/uinput`
(a udev rule with `uaccess`, as controllers have) and sets the device up in
sway. A new device pairs once, by the QR code or the 4-digit code on the TV:
being in front of the TV is what allows it, as with a controller.

**Cost.** A paired device can do all a keyboard can, a terminal included; and
anything running as the seat's user can now make input devices. The page is
plain HTTP (no phone trusts a home machine's certificate), so what is typed on
it crosses the home network unencrypted. The same page over HTTPS (Caddy, port
8893) is for computers: browsers hand over the Windows key and Alt+Tab only
there, and the owner's own computer must not react to them too. At most 900 lines, outside the shell's
budget and capped on their own.
