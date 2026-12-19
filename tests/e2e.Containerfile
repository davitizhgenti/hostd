# A clean Debian 13 that boots systemd: the machine the .deb is installed on.
FROM debian:trixie
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
    systemd systemd-sysv dbus dbus-user-session ca-certificates apt-utils >/dev/null \
 && useradd -m -s /bin/sh screen
CMD ["/sbin/init"]
