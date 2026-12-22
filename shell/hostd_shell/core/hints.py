"""What the screen tells the person about the buttons, and about the row the
cursor is on: derived from the navigator's state, never stored."""

from dataclasses import dataclass

from hostd_shell import input as inp
from hostd_shell import views
from hostd_shell.core import nav


def hints(n, pad=False):
    """[{button, what}]: what each button does now, for the open overlay or
    the current row; only what the row can do, and back where there is one.
    pad: named as a controller's buttons, not keys."""
    ov = n.overlay
    if isinstance(ov, nav.Question):
        pairs = [(inp.NEXT_TAB, "answer"), (inp.ACTIVATE, "choose"), (inp.BACK, "cancel")]
    elif isinstance(ov, nav.Level):
        pairs = [(inp.UP, "change"), (inp.BACK, "done")]
    elif isinstance(ov, nav.Options):
        pairs = [(inp.UP, "move"), (inp.ACTIVATE, "choose"), (inp.BACK, "close")]
    else:
        row = n.current_row()
        pairs = []
        if row is not None and (row.call or row.kind == views.SLIDER or row.confirm):
            pairs.append((inp.ACTIVATE, "open" if n.apps_tab() else "choose"))
            if row.sheet:
                pairs.append((inp.ACTIONS, "options"))
        elif row is not None and row.sheet:
            pairs.append((inp.ACTIVATE, "options"))
        if row is not None and row.instance:
            pairs.append((inp.CLOSE, "close"))
        if n.filter or n.in_folder() or n.in_page():
            pairs.append((inp.BACK, "back"))
    return [{"button": b, "what": w} for b, w in inp.hint_pairs(pairs, pad)]


def focus_info(row):
    """The current row as the tiles view's right side shows it: title,
    second line, state, banner (a file URL) and details."""
    if row is None:
        return {}
    return {"title": row.title, "subtitle": row.value if row.kind == views.LAUNCHER else row.subtitle,
            "badge": row.badge, "tone": row.tone, "mark": row.mark, "launcher": row.kind == views.LAUNCHER,
            "banner": "file://" + row.banner if row.banner else "", "details": row.details,
            "picture": row.picture}


@dataclass(frozen=True)
class Overlay:
    """What is over the list, as the screen draws it: the options or level
    panel (its title, the current option, the level), or the question."""
    panel: str = ""  # "options", "level" or ""
    title: str = ""
    option: int = 0
    value: str = ""
    level: int = 0
    question: str = ""
    yes: bool = False


def overlay(ov):
    """The navigator's overlay (None, Options, Level or Question) as drawn."""
    if isinstance(ov, nav.Options):
        return Overlay("options", ov.row.title, option=ov.option)
    if isinstance(ov, nav.Level):
        return Overlay("level", ov.row.title, value=ov.row.value, level=ov.row.level)
    if isinstance(ov, nav.Question):
        return Overlay(question=ov.text, yes=ov.yes)
    return Overlay()
