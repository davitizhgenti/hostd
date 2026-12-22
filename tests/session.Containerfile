# The TV's session in a container: Debian 13 booting systemd, sway on a
# headless output (no screen, no GPU), and two test apps standing in for the
# real ones: foot (a Wayland window, as Chromium) and xeyes (an X11 window
# through Xwayland, as Steam's games), and kanshi and wl-mirror for the screens.
FROM debian:trixie
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
    systemd systemd-sysv dbus dbus-user-session ca-certificates apt-utils \
    sway xwayland foot x11-apps kanshi wl-mirror >/dev/null \
 && useradd -m -s /bin/sh screen
CMD ["/sbin/init"]
