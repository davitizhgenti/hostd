# 0018: A TV app: live channels, driven like a television

**Context.** The owner wants to watch live channels (Georgian ones first) with
a remote's keys alone: it opens on a channel, not on a menu. Kodi does this and
much more, as a second big menu with its own home screen and look.

**Decision.** An optional app folder, `apps/tv`: mpv plays, and about 600 lines
of Python hold what a television adds: numbers, the previous channel, a banner,
a list. mpv is driven over its JSON IPC and draws the banner and list itself
(`osd-overlay`), so there is no UI toolkit and no Lua. A channel is listed only
if its station streams it for free itself; `channels.toml` names the page that
shows it. Rustavi 2 and TV Pirveli have no such stream: they open the page of
Silk Go, which carries them, in Chromium, and nothing is taken out of its
player. Mtavari closed on 1 May 2025.

A page takes seconds to build up, and the owner does not want to see that. So
Chromium runs from the start on a workspace of its own, and the app tells sway
to bring that forward once the programme plays; until then mpv's window shows
the channel's name. The two windows do not share a workspace: sway 1.10 draws
the wrong one when a full-screen window replaces another there. The list and
banner over a page are the same shapes, written as SVG.

At the owner's wish Chromium has uBlock Origin Lite (GPL-3.0, pinned by its
checksum): current Chromium no longer runs the full uBlock Origin, Debian's
package of it included. Neither knows the advertisements Silk Go serves from
its own server, before the programme and as banners over it, so `web.py` blocks
that server itself, and of the player only the video is drawn.

**Cost.** Chromium in the image and about 300 MB of memory while the app is
open, for two channels, and 3 to 5 seconds to change to one. Advertisements
within the broadcast stay. Stations move their streams, and Silk Go its page:
`make channels` says which streams still play. No guide, pause or recording:
the streams publish none.
