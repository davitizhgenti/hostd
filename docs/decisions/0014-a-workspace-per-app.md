# 0014: hostd places windows: a workspace per app

**Context.** With every window on one workspace, apps fought for the screen:
a rule making each new window full screen took it from the one before, which
fell back to a split, so starting a game brought Chromium (in the background)
to the front beside Steam. The menu, now on the overlay layer, no longer hides
any of this. And a game that runs inside its launcher (Steam) has no unit of
its own, so hostd could not tell it was running, nor close it.

**Decision.** hostd follows sway's window events (`swaymsg -t subscribe`,
`windows.rs`). An app's first window goes to a workspace of its own
(`hostd:<app>`), comes to the front and fills the screen; its later windows join
that workspace without taking the front. Bringing an app forward shows its
workspace. The windows on screen also count as "running" for apps whose unit is
gone (a Flatpak's own scope counts too), and closing such an app asks its
windows to close (`X-Hostd-Stop`, `flatpak kill` first where they apply).

**Cost.** About 150 lines of Rust that plan.md had left to sway's defaults
(v1 did the same in Go). A window whose app ID or class matches no app is
still placed, under its own name.
