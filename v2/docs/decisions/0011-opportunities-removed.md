# 0011: Opportunities is removed

**Context.** The Opportunities service (page, worker, FlareSolverr, menu status
page) was one of the two app folders v2 shipped, migrated from v1 on 2026-12-19.

**Decision.** Removed on 2026-12-19, at the owner's request: its units, network and
contact secret on core, and `v2/apps/opportunity` here. Its data volumes
(`hostd-opportunity_*`) and images are not deleted by this: they are the owner's to
remove (`podman volume rm`, `podman rmi`).

**Kept.** Everything it motivated is generic and stays: service status pages
(0001, `X-Hostd-Status`), the resident-engine rule (`X-Hostd-Gpu=none`, see README: GPU),
and the secret handling (0008). Records 0001, 0007 and 0008 mention it as history.
