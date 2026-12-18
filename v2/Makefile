# hostd v2: every gate CI blocks on is `make check`.
CARGO   ?= $(or $(shell command -v cargo),$(HOME)/.cargo/bin/cargo)
RUFF    ?= ruff
PYRIGHT ?= pyright
PODMAN  ?= podman

.PHONY: screen screen-golden apps check fast rust shell shell-test budget deny live e2e deb mutants clean

check: rust shell budget apps

# What the Claude Code Stop hook runs: no tool beyond cargo and python3.
fast: rust shell-test budget

rust:
	$(CARGO) fmt --check
	$(CARGO) clippy --all-targets --locked -- -D warnings
	$(CARGO) test --locked --quiet

shell:
	cd shell && $(RUFF) check --no-cache .
	cd shell && $(PYRIGHT)
	$(MAKE) shell-test

shell-test:
	cd shell && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -q

budget:
	python3 scripts/budget.py

# Licences (FOSS only), advisories, duplicate crates. CI runs it; locally if installed.
deny:
	$(CARGO) deny check

# Changed code's tests must catch a changed line (CI: on the diff of a pull request).
mutants:
	git diff origin/main -- . > target/changes.diff
	$(CARGO) mutants --in-diff target/changes.diff

# The daemon against your own user systemd: a real unit starts and stops.
live:
	$(CARGO) build --quiet
	tests/live.sh target/debug

# The package in a Debian 13 container with systemd, installed and checked.
e2e: deb
	tests/e2e.sh $(PODMAN)

deb:
	CARGO=$(CARGO) packaging/build-deb.sh

clean:
	$(CARGO) clean
	rm -rf dist

apps:
	python3 scripts/check-apps.py
	! python3 scripts/check-apps.py tests/bad-apps >/dev/null  # the check catches a broken one

# The shell's screens in its Qt test container (shell/screen/Containerfile):
# behaviour, layout at every size, golden images, the daemon client.
SCREEN = $(PODMAN) run --rm -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/v2/shell:/v2/shell/tests \
	-v $(CURDIR):/v2:Z -w /v2/shell/screen hostd-shell-test
screen:
	$(PODMAN) build -q -t hostd-shell-test -f shell/screen/Containerfile shell/screen >/dev/null
	$(SCREEN) python3 -m unittest -q

# Accept the screens as they render now (review shell/screen/out/index.html and the diff first).
screen-golden:
	$(SCREEN) env HOSTD_GOLDEN=update python3 -m unittest test_golden
