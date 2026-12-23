# hostd v2: every gate CI blocks on is `make check`.
CARGO   ?= $(or $(shell command -v cargo),$(HOME)/.cargo/bin/cargo)
RUFF    ?= ruff
PYRIGHT ?= pyright
PODMAN  ?= podman

.PHONY: remote tv channels screen screen-golden apps check fast rust shell shell-test budget tokens session deny live e2e deb mutants clean

check: rust shell budget tokens apps

# What the Claude Code Stop hook runs: no tool beyond cargo and python3.
fast: rust shell-test budget tokens

rust:
	$(CARGO) fmt --check
	$(CARGO) clippy --all-targets --locked -- -D warnings
	$(CARGO) test --locked --quiet

shell:
	$(RUFF) check --no-cache shell apps
	cd shell && $(PYRIGHT)
	$(PYRIGHT) --pythonversion 3.13 apps/remote/core.py
	$(PYRIGHT) --pythonversion 3.13 apps/tv/core.py apps/tv/draw.py
	$(MAKE) shell-test

shell-test:
	cd shell && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -q
	cd apps/remote && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -q tests.test_core
	cd apps/tv && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -q tests.test_core tests.test_web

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

# The TV's session (sway headless, hostd, the shell, real windows) in a container.
session: deb
	tests/session.sh $(PODMAN)

deb:
	CARGO=$(CARGO) packaging/build-deb.sh

clean:
	$(CARGO) clean
	rm -rf dist

# Theme.qml and tokens.json are written from shell/tokens.toml: never by hand.
tokens:
	python3 scripts/tokens.py --check

apps:
	python3 scripts/check-apps.py
	python3 scripts/check-apps.py --selftest  # and it does catch a broken one

# The shell's screens in its Qt test container (shell/screen/Containerfile), stopped after 10 minutes if they hang:
# behaviour, layout at every size, golden images, the daemon client.
SCREEN = timeout 600 $(PODMAN) run --rm -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/repo/shell:/repo/shell/tests \
	-v $(CURDIR):/repo:Z -w /repo/shell/screen hostd-shell-test
screen:
	$(PODMAN) build -q -t hostd-shell-test -f shell/screen/Containerfile shell/screen >/dev/null
	$(SCREEN) sh -c "ls test_*.py | xargs -P 4 -n 1 python3 -m unittest -q"

# The remote's page (apps/remote) in a real browser against its real server. Its input
# device is a recorder: a real one would move this machine's mouse.
remote:
	$(PODMAN) build -q -t hostd-remote-test -f apps/remote/tests/Containerfile apps/remote/tests >/dev/null
	sed -n 's/.*def \(test_[a-z_]*\).*/\1/p' apps/remote/tests/test_page.py | xargs -P 4 -I{} timeout 90 \
		$(PODMAN) run --rm --shm-size 1g -e PYTHONDONTWRITEBYTECODE=1 -v $(CURDIR)/apps/remote:/remote:ro \
		-w /remote/tests hostd-remote-test python3 -m unittest -q test_page.Page.{}

# The TV app itself (mpv, Chromium) on a headless sway, with test pictures as channels, on a
# 1360x768 and a 1920x1080 screen. What it showed is kept in target/tv.
tv:
	$(PODMAN) build -q -t hostd-tv apps/tv >/dev/null
	$(PODMAN) build -q -t hostd-tv-test -f apps/tv/tests/Containerfile apps/tv/tests >/dev/null
	mkdir -p target/tv
	for s in 1360x768 1920x1080; do sed -n "s/.*def \(test_[a-z_]*\).*/$$s \1/p" apps/tv/tests/test_tv.py; done | \
		xargs -P 3 -L 1 sh -c 'timeout 100 $(PODMAN) run --rm --shm-size 1g --userns keep-id -e HOME=/tmp -e SIZE=$$0 -e OUT=/out \
		-v $(CURDIR)/target/tv:/out -v $(CURDIR)/apps/tv:/app:ro hostd-tv-test python3 -B -m unittest -q /app/tests/test_tv.py -k $$1'

# Which channels answer now, and how sharp. Not in check: a station off the air must not block a commit.
channels:
	$(PODMAN) build -q -t hostd-tv apps/tv >/dev/null
	$(PODMAN) run --rm -v $(CURDIR):/repo:ro hostd-tv python3 -B /repo/scripts/check-channels.py

# Accept the screens as they render now (review shell/screen/out/index.html and the diff first).
screen-golden:
	$(SCREEN) env HOSTD_GOLDEN=update python3 -m unittest test_golden
