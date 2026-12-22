#!/usr/bin/env python3
"""The size budget of plan.md, and its module rule.

Counts code lines (not blank, not comments) that are not tests: Rust under
src/ up to each file's #[cfg(test)], and the shell's Python and QML outside
its tests. Fails when a budget is exceeded, or when a Rust module's doc
comment does not say what it connects."""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUDGET = {"rust": 3000, "shell": 6000, "remote": 900, "tv": 600}


def code_lines(text, comment):
    return sum(1 for line in text.splitlines() if line.strip() and not line.strip().startswith(comment))


def rust():
    total, missing = 0, []
    for f in sorted((ROOT / "src").rglob("*.rs")):
        text = f.read_text()
        total += code_lines(text.split("#[cfg(test)]")[0], "//")
        if "Connects:" not in text.split("\n\n")[0]:
            missing.append(str(f.relative_to(ROOT)))
    return total, missing


def shell():
    total = 0
    base = ROOT / "shell"
    for f in sorted(base.rglob("*")):
        if {"tests", "screen"} & set(f.relative_to(base).parts) or not f.is_file():
            continue
        if f.suffix == ".py" or f.name == "hostd-shell":
            total += code_lines(f.read_text(), "#")
        elif f.suffix == ".qml":
            total += code_lines(f.read_text(), "//")
    return total


def remote():
    """apps/remote: its Python and its page, without comments, tests and what is generated."""
    base, total = ROOT / "apps" / "remote", 0
    for f in [*base.glob("*.py"), *(base / "page").glob("*")]:
        if f.suffix != ".png" and f.name not in ("tokens.css", "wave.svg", "icon.svg"):
            total += code_lines(f.read_text(), "//" if f.suffix == ".js" else "#" if f.suffix == ".py" else "<!--")
    return total


def tv():
    return sum(code_lines(f.read_text(), "#") for f in (ROOT / "apps" / "tv").glob("*.py"))


def main():
    r, missing = rust()
    s = shell()
    ok = True
    for name, n in (("rust", r), ("shell", s), ("remote", remote()), ("tv", tv())):
        over = n > BUDGET[name]
        ok &= not over
        print(f"{name:6} {n:5} / {BUDGET[name]} code lines{'  OVER BUDGET' if over else ''}")
    for m in missing:
        print(f"{m}: its first doc comment does not say what it connects (\"Connects: A → B\")")
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
