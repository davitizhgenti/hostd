# 0006: The coverage floor leaves out the D-Bus adapter and main

**Context.** The plan sets an 80% line-coverage floor. `units.rs` only speaks
D-Bus to the user's systemd and `bin/hostd.rs` only wires the parts together;
unit tests cannot reach either without a real systemd.

**Decision.** CI measures coverage with `--ignore-filename-regex
'(src/units\.rs|src/bin/hostd\.rs)'` and fails under 80%. Those two files are
exercised for real by `make live` (the daemon against a user systemd) and
`make e2e` (the package on a booted Debian 13).

**Cost.** A bug in them is caught by the slower tests, not by the coverage gate.
