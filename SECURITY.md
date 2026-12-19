# Security

hostd runs as an ordinary user and never needs root after the package is installed. Its API is a
unix socket whose file mode (0600) is the access control; other devices reach it only through Caddy
(HTTPS, with a password). Updates are signed: apt checks the release key, and a version that does not
come up healthy is rolled back by itself.

## Reporting a vulnerability

Report it privately through GitHub: the repository's **Security** tab, **Report a vulnerability**.
Please do not open a public issue.
