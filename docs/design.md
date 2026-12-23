# The TV menu's design

A modern take on the PSP's cross with the clean style of a console's shelf
view: categories in one row, the current one a lit square; the current
category's items in a column straight down from it, the current item a card;
the current item's banner filling the right of the screen and fading into the
background; a quiet wave of light drifting behind it all.

## The rules, and what checks each

Every rule below is enforced by a test, so a change that breaks one fails
`make check` or `make screen`, not just a review.

| Rule | Where it lives | Checked by |
| --- | --- | --- |
| Every color, size, corner and duration is a token | `shell/tokens.toml` → `scripts/tokens.py` writes `Theme.qml` and `tokens.json` | `make tokens` (fails if they are out of date); `tests/test_shell.py` `Style` (no color, corner or duration literal in QML) |
| One corner for everything square: cards, tiles, key caps, the current category | `[radius] card` | `Style.test_corners_and_durations_are_tokens` |
| Text is `Txt`: one of four roles, one line, cut with an ellipsis at its width | `qml/Hostd/Txt.qml` (`lines` > 1 only where its box grows with it) | `Style.test_text_is_only_txt`, `Style.test_txt_never_wraps` |
| No text runs into another or leaves the screen, in any state, at any size | the layout below | `screen/test_guard.py`: every golden state at 1280×800, 1920×1080 and 3840×2160, and with names far too long to fit |
| Every position comes from the layout contract | `qml/Hostd/Place.qml` | `screen/test_layout.py` |
| Only what the user did animates (a move, a panel opening), never a new size or rows arriving | intent properties (`shown`, `at`, `moving`) | `screen/test_layout.py` `NoSlide` |
| The look is the same at every size | sizes scale with the screen's height (never below 70 %) | `screen/test_golden.py` (golden images), `test_layout` |

## The grid

`Place.qml` is the contract. In short:

- **The axis** runs down through the current category and every item's icon,
  at `layout.cross-left` (left of the centre, so the banner has the right).
- **The row band** (`cross-y` .. `rowBottom`): the category icons, the
  current one on a lit square (`categoryTile`) with its name under it.
  Nothing from the list enters it. A category that would cross the safe margin
  is not shown at all.
- **The list block**: `column-width` wide from `cross-left`; icons centred in
  the icon column on the axis, titles at `text`, states ending at `trailEnd`.
  The current item is a card at the list's top; passed items fade above it.
- **The banner**: `banner-width` at the right edge, drawn in strips of rising
  opacity, at most 60 % strong, so the clock and hints over it stay readable.
- **A service page's picture** (the remote's QR code): `layout.picture` square,
  at the right edge, level with the list, over the wave and never dimmed.
- **The wave**: `wave-top`, `wave-height`, the `wave-a`/`wave-b` hues; one
  drift across in `motion.wave`, still when `Theme.animate` is 0 (the tests).
- **The clock's corner**, top right: time, date, the connection (quiet while the
  internet answers, its icon in the danger color when it does not), the summary.
- **Reserved**: the safe margin on every edge (`layout.safe-margin`); the
  bottom for the hints and the message, which is cut before the hints.

## Changing the look

1. Change `shell/tokens.toml` (or `Place.qml` for a position), then run
   `python3 scripts/tokens.py`.
2. `make screen`: the guard and the layout tests must pass as they are.
3. Review `shell/screen/out/index.html`, then accept the new images with
   `make screen-golden` and review their diff in git.

## The TV app

`apps/tv/draw.py` draws over the picture in the same look, from the same tokens
(`apps/tv/tokens.json`): the banner and a typed number are dark boxes at the safe
margin, and the list is a column at the left with one light row, the lit channel.
`make tv` keeps pictures of each in `target/tv`; look at them after a change.

## The remote's page

`apps/remote/page` is the same look in the hand: the colors, corner, timing and
type of `tokens.toml` (`tokens.css`, type at 0.625 of the TV's), one lit square
for what is current (OK; the whole page while a computer is captured), the wave
under the touchpad. `make remote` holds it to the same rule in a real browser,
from a 320 px phone to a computer: no text over another or off the screen, and
no button under 48 px.
