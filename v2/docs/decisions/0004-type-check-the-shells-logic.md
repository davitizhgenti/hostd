# 0004: pyright checks the shell's logic, not its Qt glue

**Context.** The plan asked for `pyright --strict` on the shell. PySide6's
type stubs make the Qt glue (ui/, app, daemon, shell, icons, models, bus)
report dozens of false errors (old-style enums, `Signal` attributes), while
the shell's decisions live in pure modules.

**Decision.** `shell/pyrightconfig.json` checks `core/`, `views`, `background`,
`menu`, `notices`, `input` and `api` in standard mode: zero errors, enforced.
The glue is covered by the screen tests (golden images, behaviour). Strict
mode is turned on module by module as each is touched.

**Cost.** The glue's types are not checked; it stays thin so that matters little.
