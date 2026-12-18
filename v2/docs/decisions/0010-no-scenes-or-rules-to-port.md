# 0010: No scenes or rules to port (M4)

**Context.** M4 ports the scenes and rules in use to scripts and systemd units.

**Decision.** core has none (`~/.config/hostd/` has no scenes or rules, and its
scripts folder is empty, checked 2026-12-19). Nothing is ported; the README
describes how to add one: a script that calls `hostctl` for a scene, a systemd
unit with a `.path`, `.timer` or udev trigger for a rule.

**Cost.** None.
