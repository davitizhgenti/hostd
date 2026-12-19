# 0009: The apt repository lives on the "apt" branch

**Context.** GitHub Pages is replaced as a whole by each deploy, and the docs
site already deploys there: a repository on Pages would be wiped.

**Decision.** `v2-release.yml` adds each release's .deb to the `apt` branch,
keeps the five newest (so a rollback has the one before), and signs
`InRelease` with the release key. Machines read it from
`https://raw.githubusercontent.com/davitizhgenti/hostd/apt` (`hostd.sources`).
The package ships the source and the public key only once
`packaging/hostd-archive.asc` exists; until then updates are off.

**Cost.** Releases depend on GitHub; the signature, not the host, is what apt trusts.
