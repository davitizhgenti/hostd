"""One set of verbs for every input: keys, the mouse and controllers.

The shell acts on verbs only, so the keyboard, the mouse and a pad do the
same thing everywhere (a pad's buttons: core/pad.py).
"""

UP, DOWN, LEFT, RIGHT = "up", "down", "left", "right"
PAGE_UP, PAGE_DOWN = "page_up", "page_down"
ACTIVATE, BACK, ACTIONS, CLOSE = "activate", "back", "actions", "close"
NEXT_TAB, PREV_TAB = "next_tab", "prev_tab"
HOME = "home"  # back to the first category, first item

VERBS = (UP, DOWN, LEFT, RIGHT, PAGE_UP, PAGE_DOWN, ACTIVATE, BACK, ACTIONS, CLOSE, NEXT_TAB, PREV_TAB, HOME)

# Qt's key names (Qt.Key's members).
_KEYS = {
    "Key_Up": UP, "Key_Down": DOWN, "Key_Left": LEFT, "Key_Right": RIGHT,
    "Key_PageUp": PAGE_UP, "Key_PageDown": PAGE_DOWN,
    "Key_Return": ACTIVATE, "Key_Enter": ACTIVATE, "Key_Space": ACTIVATE, "Key_Select": ACTIVATE,
    "Key_Escape": BACK, "Key_Backspace": BACK, "Key_Back": BACK,
    "Key_Menu": ACTIONS,
    "Key_Delete": CLOSE,
    "Key_Tab": ACTIONS, "Key_Backtab": PREV_TAB,  # Tab: every keyboard has it, few laptops the Menu key
}

def verb_for_key(name, shift=False, typing=False):
    """The verb for a key (Qt's name, "Key_Up"), or None for a key the
    shell does not take (a letter: typed into the filter).

    typing: the filter has text, so Space and Backspace edit it."""
    if name == "Key_F10" and shift:
        return ACTIONS
    if name == "Key_Tab" and shift:
        return PREV_TAB
    if typing and name in ("Key_Space", "Key_Backspace"):
        return None
    return _KEYS.get(name)


# What each verb is called on the screen: the hints name the keys, or the
# pad's buttons once a pad was used (a pad closes an app from its options).
KEYS = {ACTIVATE: "Enter", BACK: "Esc", ACTIONS: "Tab", CLOSE: "Del", NEXT_TAB: "◀ ▶", UP: "▲ ▼"}
PAD = {ACTIVATE: "A", BACK: "B", ACTIONS: "Y", NEXT_TAB: "◀ ▶", UP: "▲ ▼"}


def hint_pairs(pairs, pad=False):
    """[(key, what)] for [(verb, what)]; verbs with no key are left out."""
    names = PAD if pad else KEYS
    return [(names[v], what) for v, what in pairs if v in names]


def hint_text(pairs):
    """'Enter open   Esc back' for [(ACTIVATE, "open"), (BACK, "back")]."""
    return "   ".join(f"{b} {what}" for b, what in hint_pairs(pairs))
