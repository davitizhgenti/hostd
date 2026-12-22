# 0013: Updates come from GitHub releases, not an apt repository

Replaces 0009.

**Context.** The signed apt repository on the `apt` branch (0009) was never
switched on: it needed a release key, a secret holding its private half, and a
branch CI writes to. The owner wants machines to update from GitHub as such.

**Decision.** A tag `v<version>` makes a GitHub release with the .deb and its
`SHA256SUMS` attached (`release.yml`). `hostd-update.timer` (daily) runs
`/usr/lib/hostd/update`: it reads the newest release from GitHub's API, installs
its .deb with `apt-get install` if it is newer than the one installed (after
checking it against `SHA256SUMS`), restarts every user's hostd, and if one does
not answer, installs the version from before again. Each version installed is
kept in `/var/cache/hostd`, so going back needs no network; the version a
machine was installed with by hand is fetched from its own release first.

**Cost.** No signature: HTTPS to github.com and the GitHub account are what
is trusted (the checksums only catch a broken download). A release marked
"pre-release" or a draft is not seen (`/releases/latest`). The updater is a
short Python script instead of none.
