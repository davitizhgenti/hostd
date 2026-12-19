# 0001: Service status pages pass through hostd

**Context.** The plan cut everything hostd did beyond glue, but the menu's
service pages (Opportunities shows what it is fetching) are used, and the
shell's page code is tested and spread through its navigation.

**Decision.** A Quadlet unit may name `X-Hostd-Status=http://127.0.0.1:PORT/PATH`.
hostd answers `GET /v1/catalog/{id}/status` with that URL's JSON, unchanged
(`cmd::http_get`, about 25 lines). The shell's page code stays as it is.

**Cost.** hostd makes local HTTP requests; only `http://` to a host:port, 5 s timeout.
