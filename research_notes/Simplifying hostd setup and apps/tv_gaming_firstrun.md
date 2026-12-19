# TV/couch Linux systems: console-like boot, first-run, updates and app integration (SteamOS 3, Bazzite, ChimeraOS, Batocera, LibreELEC, Jovian-NixOS, Aeon/Fedora Atomic)

Research date: 2026-12-18. Many sources are third-party guides of mixed quality; primary sources (GitHub repos, official docs/wikis) are flagged where used. Older items are dated.

## 1. Booting straight into Steam Big Picture and keeping games inside it

### Takeaway
Every console-like distro does the same thing. A display manager autologs into a dedicated Wayland session ("gamescope-session"). That session runs gamescope as the compositor and Steam as its only client, with SteamOS-specific flags (`steam -gamepadui -steamos3 -steampal -steamdeck`). "Switch to Desktop" is not done by Steam itself. Steam calls a distro-supplied `steamos-session-select` script that rewrites the autologin session and restarts the display manager. All the gamescope distros use native (not Flatpak) Steam. Flatpak Steam in Big Picture has a record of power-menu and fullscreen bugs.

### Cited Findings
**Session architecture**
- ChimeraOS's gamescope-session-plus is a generic base and provides no user session itself. Each session is a file in `/usr/share/gamescope-session-plus/sessions.d/<name>` that must set `CLIENTCMD`, plus a `.desktop` file in `/usr/share/wayland-sessions/` whose Exec calls `gamescope-session-plus <name>`. User overrides come from `~/.config/environment.d/gamescope-session-plus.conf`: SCREEN_WIDTH/HEIGHT, OUTPUT_CONNECTOR, ADAPTIVE_SYNC, ENABLE_GAMESCOPE_HDR, CUSTOM_REFRESH_RATES, CLIENTCMD and GAMESCOPECMD. The README's example is even a VLC session (`CLIENTCMD="vlc my-video.mp4"`). — [ChimeraOS/gamescope-session (GitHub)](https://github.com/ChimeraOS/gamescope-session)
- gamescope only shows windows that have the `STEAM_GAME` X property. The main client window uses 769 (the value Steam uses for itself), and other windows overlay on top. Steam sets it to the appid when it launches a game. ChimeraOS ships `gamescope-fg` to launch non-Steam apps with that property. — [ChimeraOS/gamescope-session](https://github.com/ChimeraOS/gamescope-session)
- The Steam session file in gamescope-session-steam sets `CLIENTCMD="steam -gamepadui -steamos3 -steampal -steamdeck"`. It also exports many STEAM_GAMESCOPE_* capability variables (VRR, HDR, tearing, NIS, dynamic FPS limiter), STEAM_USE_MANGOAPP, reboot/shutdown sentinel files (`/tmp/steamos-reboot-sentinel`, `/tmp/steamos-shutdown-sentinel`), STEAM_ENABLE_VOLUME_HANDLER, STEAM_ALLOW_DRIVE_UNMOUNT, STEAM_DISABLE_AUDIO_DEVICE_SWITCHING (WirePlumber handles audio switching), `QT_IM_MODULE=steam`/`GTK_IM_MODULE=Steam` (Steam's on-screen keyboard), and `SRT_URLOPEN_PREFER_STEAM`. — [gamescope-session-steam sessions.d/steam (GitHub raw)](https://raw.githubusercontent.com/ChimeraOS/gamescope-session-steam/main/usr/share/gamescope-session-plus/sessions.d/steam)
- If the session dies quickly, the same file's `short_session_recover()` deletes the Widevine cache, re-extracts a Steam bootstrap tarball from `/etc/first-boot/`, then falls back with `steamos-session-select desktop`. On the first start it pre-extracts a bundled Steam bootstrap so the first boot doesn't download the whole client. — [gamescope-session-steam](https://raw.githubusercontent.com/ChimeraOS/gamescope-session-steam/main/usr/share/gamescope-session-plus/sessions.d/steam)

**Autologin and "Switch to Desktop"**
- When the user picks "Switch to Desktop", Steam runs `steamos-session-select`. Non-SteamOS distros must provide this script (for example `steamos-session-select gamescope|desktop`). arch-deckify generates an SDDM autologin config in /etc plus that script. — [arch-deckify (GitHub)](https://github.com/unlbslk/arch-deckify); [gamescope-session-tools](https://github.com/Givemegitpls/gamescope-session-tools); [search summary of CachyOS issues](https://github.com/CachyOS/gamescope-session/issues/28)
- On the Deck, the autologin session lives in `/etc/sddm.conf.d/zz-steamos-autologin.conf` (`Session=gamescope-wayland.desktop`). `steamos-session-select plasma` switches once and `plasma-persistent` makes desktop the default. — [CachyOS forum](https://discuss.cachyos.org/t/how-to-avoid-steamos-autologin/23162); [steamdeck.ca](https://steamdeck.ca/how-tos/how-to-always-start-steam-deck-in-desktop-mode/6)
- Common breakage: "Switching to Desktop..." hangs, or the switch drops straight back into Gaming Mode, because a stale/overriding autologin conf (`zz-steamos-autologin.conf`, `zzt-holo-temp-login.conf`) wins. CachyOS's fix was `steamosctl switch-to-game-mode` (SteamOS Manager). niri-shift restores desktop autologin from a cleanup trap whenever gamescope exits. — [CachyOS/gamescope-session #28](https://github.com/CachyOS/gamescope-session/issues/28); [CachyOS-Handheld #129](https://github.com/CachyOS/CachyOS-Handheld/issues/129); [niri-shift PR #6](https://github.com/ind4skylivey/niri-shift/pull/6)
- Bazzite-Deck (the image recommended for HTPCs) auto-boots into Steam Gaming Mode. Desktop Mode is reached from Steam's power menu, and first-boot user setup creates a "Return to Game Mode" desktop shortcut. Gaming Mode needs a modern AMD GPU; Intel Arc works with minor caveats and Nvidia is "beta with major caveats". — [Bazzite HTPC install docs](https://docs.bazzite.gg/General/Installation_Guide/Installing_Bazzite_for_HTPC_Setups/); [DeepWiki bazzite steam integration](https://deepwiki.com/ublue-os/bazzite/7.2-steam-integration-and-configuration)
- Jovian-NixOS gives a "Steam Deck-like experience on other x86_64 devices". Its docs warn that NVIDIA "may have issues". I could not retrieve the exact option set from the Configuration page (`jovian.steam.enable`/`autoStart`/`desktopSession` are the names I recall, but they are unverified here). — [Jovian-NixOS docs](https://jovian-experiments.github.io/Jovian-NixOS/getting-started.html)

**Flatpak Steam and Big Picture / -gamepadui**
- In practice native Steam is required for Gaming Mode. Bazzite community discussion (2025 Fedora 32-bit debate) says "installing Steam as a flatpak removes the ability to boot into gaming mode". gamescope plus Steam's Gaming Mode can't be served from inside a Flatpak, and the Flatpak "is not official and does not support all features". — [Lemmy thread](https://lemmy.ml/post/32210270) (community, not official docs)
- Flatpak Big Picture bugs: Shutdown from the Big Picture power menu goes black and does nothing. The logs show "lsb_release: command not found" and a D-Bus "name is not activatable" error, i.e. sandbox/logind access. — [steam-for-linux #9550](https://github.com/ValveSoftware/steam-for-linux/issues/9550). Other bugs: no boot animation and invisible menu options on Debian 12 (not seen with native Steam) — [#10568](https://github.com/ValveSoftware/steam-for-linux/issues/10568); Big Picture ignores the fullscreen setting and opens windowed — [flathub #1112](https://github.com/flathub/com.valvesoftware.Steam/issues/1112); slowness, which also happens with native Steam — [flathub #1350](https://github.com/flathub/com.valvesoftware.Steam/issues/1350). These reports are mostly 2023-2024.
- The Batocera wiki says Flatpak Steam "currently does not support PS4/5 controllers correctly". — [Batocera wiki: Steam](https://wiki.batocera.org/systems:steam)
- Cold-start via URL: I found no authoritative statement on what `steam://rungameid/<id>` does when Steam isn't running on Linux. Old Windows-era forum advice says a cold start follows the "Start Steam in Big Picture Mode" setting, but that setting has been reported to un-tick itself. Explicit flags (`-bigpicture`, `-nobigpicture`) override it. A 2026 issue says Steam ignores the setting in SteamOS desktop mode. — [steam-for-linux #13398](https://github.com/ValveSoftware/steam-for-linux/issues/13398); [Steam forum](https://steamcommunity.com/discussions/forum/1/1319962599256404729)
- A Kodi-on-SteamOS user auto-starts a non-Steam shortcut in Game Mode with a systemd user unit (`Requires/After=gamescope-session.service`, `ExecStart=/usr/bin/steam steam://rungameid/<id>`, plus a `sleep 14` so it runs after the boot animation). Because Steam is already running, the URL is forwarded to the running instance. Getting the shortcut ID right was fiddly: Flatpak shortcuts showed extra IDs that didn't work, and the author took the ID from a desktop shortcut created by Steam. — [Kodi forum](https://forum.kodi.tv/archive/index.php?thread-381473.html=)

### Inferences
- For hostd (sway + Qt shell + Flatpak Steam `-gamepadui`), the safest way to keep games inside Big Picture is to never cold-start Steam from a URL. Start Steam once yourself as `flatpak run com.valvesoftware.Steam -gamepadui` (optionally with `-silent` to preload it in the background) and keep it resident. Then send `steam://rungameid/<id>` to the already-running instance. A cold start through the URL handler can open the desktop UI.
- `-steamos3`/`-steampal`/`-steamdeck` make Steam act as if it owns the machine: it expects `steamos-session-select`, the reboot/shutdown sentinels and steamos-update. Outside gamescope, and inside a Flatpak sandbox, they would probably cause more breakage than benefit. That is unverified, so test before adopting. Plain `-gamepadui` is the reasonable flag set for hostd.
- The Flatpak power-menu bug (#9550) means hostd should own power actions (sleep/shutdown in its own shell or via a host-side helper), or wire Steam's power menu through a portal or host bridge. Don't rely on Steam's power menu in the sandbox.
- Copy gamescope-session's crash-loop protection (`short_session_recover`): if Steam or the shell dies N times quickly, reset Steam's caches/bootstrap and fall back to a safe shell.
- Switching from sway + shell to a gamescope-session-plus session would make Steam the compositor owner. That needs native Steam, and the ecosystem (Bazzite, ChimeraOS, Jovian) is AMD-first with Nvidia caveats.

### Gaps
- I didn't verify Valve's own SteamOS session script (`steamos-session`/`steam-launcher`) directly. The flag list above comes from ChimeraOS's copy.
- I didn't verify Jovian-NixOS option names (the config page wasn't retrieved).
- I found no 2025-2026 primary source on the current state of Flatpak Steam plus `-gamepadui` specifically (as opposed to `-bigpicture`), or on whether #9550 is fixed.

## 2. Integrating non-Steam apps and emulators; Steam-as-launcher vs own shell

### Takeaway
The gamescope distros make Steam the only launcher and push everything else into it as "non-Steam game" shortcuts (shortcuts.vdf). ChimeraOS does it remotely through a web app (port 8844). EmuDeck does it with Steam ROM Manager. This works, but it is brittle: Steam must be closed while shortcuts are written, it must be restarted to see them, shortcut IDs are unstable, and apps launched outside Steam are invisible or unfocusable in gamescope. Batocera and LibreELEC instead own the whole UI (EmulationStation/Kodi) and treat Steam or containers as plug-ins.

### Cited Findings
- ChimeraOS: after first boot you log into Steam (Gamepad UI). Games are added from another device's browser at `http://chimeraos.local:8844`, authenticated with a password shown on the TV. Everything installed via the web app (Epic/GOG via store login, Flathub apps, ROMs uploaded with artwork) is "added to Steam automatically". Steam must be restarted to see new entries, and the web app can do that restart. Steam games can be launched remotely via `/launch/<appid>`. — [ChimeraOS wiki: Getting Started](https://github.com/ChimeraOS/chimeraos/wiki/Getting-Started); [ChimeraOS wiki FAQ](https://github.com/ChimeraOS/chimeraos/wiki/FAQ); [Emulation wiki](https://github.com/ChimeraOS/chimeraos/wiki/Emulation)
- The Chimera app also handles "Steam session / system event handling (restart Steam, volume, restart system etc...)" and applies game fixes such as "automatically enabling controller support". — [ChimeraOS wiki: Feature Details](https://github.com/ChimeraOS/chimeraos/wiki/Feature-Details)
- EmuDeck uses Steam ROM Manager (optional) to add ROMs and the emulators themselves as non-Steam shortcuts, or ES-DE as a single frontend shortcut. Rules: close Steam fully before saving, re-run SRM every time games are added, don't enable Proton on ROM shortcuts. In-Game-Mode alternative: the Decky plugin "Add Non-Steam Games". — [EmuDeck FAQ](https://manual.emudeck.com/faq/)
- Community bazzite-htpc adds `ujust setup-htpc`, which installs Waydroid with Android TV, the Kodi flatpak and SmartTube, and creates Steam shortcuts so they appear in Game Mode. — [adriebaselmans/bazzite-htpc](https://github.com/adriebaselmans/bazzite-htpc)
- Flatpak Chromium as a Steam shortcut: Target `/usr/bin/flatpak`, launch options `run --branch=stable --arch=x86_64 --command=/app/bin/chromium --file-forwarding org.chromium.Chromium @@u @@`. Gamepad in Chrome needs `flatpak override --filesystem=/run/udev:ro`. Kiosk-mode web apps exit via STEAM > Exit Game. — [jiwonc.net](https://jiwonc.net/using-web-apps-on-the-steam-decks-gaming-mode/); [Heroic wiki Steam Deck](https://github.com/Heroic-Games-Launcher/HeroicGamesLauncher/wiki/Steam-Deck); [web app generator guide](https://steam-deck-web-app-generator.vercel.app/guides/steam-deck-web-browser)
- An app started as a background process (Popen) has no Steam appid, so gamescope never focuses it. The same Flatpak launched via a non-Steam shortcut works. — [nightjar issue #340](https://github.com/RamazanKara/nightjar/issues/340)
- Batocera: EmulationStation is the shell. Steam is one "system" inside it (Flatpak-based, with the PS4/5 controller caveat above). — [Batocera wiki: Steam](https://wiki.batocera.org/systems:steam)

### Inferences
- "Make Steam the launcher" is simplest only if (a) Steam is native and runs as the gamescope session client, and (b) the app set is small and stable. hostd has Dolphin, Chromium and background services, and hostd's shell already handles status, services and device caps. Moving to Steam-as-launcher would mean writing shortcuts.vdf (binary VDF, Steam must be closed), restarting Steam, and losing hostd's own status UI. Keeping hostd's own menu, with Steam as one tile that hands off to a resident `-gamepadui` instance, is less fragile.
- What's worth copying from ChimeraOS: a LAN web UI with a pairing code shown on the TV, for adding ROMs/apps/settings from a phone. Entering text on a TV with a controller is the main pain point all these systems route around.
- If hostd ever wants hostd apps visible inside Big Picture (for users who live in Steam), an optional "export to Steam shortcuts" step (as SRM does) is the escape hatch. It shouldn't be the primary model.

### Gaps
- I didn't research shortcuts.vdf format/location details (expected `userdata/<id>/config/shortcuts.vdf`) or Valve's handling of shortcut IDs.
- I found no comparative data (user studies or reviews) on Steam-as-launcher vs custom frontends.

## 3. First-run experience and safe updates

### Takeaway
The best first runs are short and controller-only: language, timezone, Wi-Fi, a forced update with automatic reboot, then the Steam login (SteamOS). Batocera adds a "hold a button to map controller" step and a pre-boot config file for headless Wi-Fi. Updates are image-based everywhere: SteamOS A/B partitions via RAUC/casync, Bazzite bootc/rpm-ostree with the previous deployment in GRUB, ChimeraOS frzr btrfs subvolumes, Aeon transactional-update btrfs snapshots. Updates download in the background and take effect on reboot, and you can roll back by picking the old entry at boot.

### Cited Findings
**First run**
- SteamOS (3.7+, official recovery image) runs language, timezone, Wi-Fi, a required update to the Main channel with automatic reboot ("do not force a reboot"), then the Steam login. The update won't proceed without a connection to the Steam network. — [Lenovo support](https://support.lenovo.com/ca/en/solutions/ht517492-how-to-install-steamos); [rogallylife](https://rogallylife.com/2025/05/23/how-to-install-steamos-on-the-rog-ally/). Guides advise wired Ethernet for the first update and having the Steam Guard code ready. — [survivalconfigs](https://survivalconfigs.com/reference/steamos/install-steamos) (third-party)
- Bazzite-Deck: the first boot shows the deployment screen and a few setup steps. The next boot goes into Gaming Mode, where you log into Steam and reboot. — [Bazzite HTPC docs](https://docs.bazzite.gg/General/Installation_Guide/Installing_Bazzite_for_HTPC_Setups/); [Bazzite post-install](https://docs.bazzite.gg/General/Installation_Guide/post-installation/)
- ChimeraOS: "a few basic setup screens" after install, then the Steam login. — [ChimeraOS wiki Getting Started](https://github.com/ChimeraOS/chimeraos/wiki/Getting-Started)
- Batocera: the first boot expands the userdata partition and reboots by itself. EmulationStation then asks you to hold a button to map the controller (Xbox, DualSense, Switch Pro and 8BitDo are auto-mapped). Wi-Fi is set via MAIN MENU > NETWORK SETTINGS, or before first boot by editing `batocera.conf` (`wifi.enabled=1`, `wifi.ssid`, `wifi.key`); the key is re-written encrypted after boot. Updates: UPDATES & DOWNLOADS, stable/beta (`updates.type`). Files are added via the web UI at `http://batocera:1234` or the Samba share `\\BATOCERA`. — [retrohandheldhq 2026 guide](https://retrohandheldhq.com/posts/batocera/); [retrotechlab](https://www.retrotechlab.com/how-to-set-up-batocera-on-mini-pc-installation-configuration-guide/) (third-party; the web UI port comes from a single source)
- LibreELEC: a Kodi setup wizard sits over the home screen on first boot (it doesn't ask for a timezone). There's no package manager: everything is a Kodi/LibreELEC add-on, and SSH is enabled from the LibreELEC settings add-on. — [raspberry.tips](https://raspberry.tips/en/raspi-media-center/libreelec-raspberry-pi-install)
- Aeon: image-based install via tik (UEFI only), so every install starts with an identical configuration. — [LWN 2024](https://lwn.net/Articles/977987/)

**Safe updates and rollback**
- SteamOS writes a new read-only rootfs to the inactive A/B partition set using RAUC plus casync (desync), signed by `/etc/rauc/keyring.pem`. Block-level sync restores a pristine state even if the user modified the partition. The client is `steamos-atomupd-client`, and `steamos-update` exits 0 when an update was applied/available and 7 when up to date. The previous slot remains the rollback target. — [iliana.fyi (2023)](https://iliana.fyi/blog/build-your-own-steamos-updates/); [DeepWiki steamos-customizations](https://deepwiki.com/pattontim/steamos-customizations); [steamos-update man](https://linuxcommandlibrary.com/man/steamos-update)
- Bazzite: `ujust update` updates the image, Flatpaks and containers in one step. If an update won't boot, pick the previous `ostree:1` entry in GRUB, then run `rpm-ostree rollback` (or `sudo bootc rollback` with no layered packages). By default only current and previous are kept; pin with `ostree admin pin`. `brh` rebases to dated tags within about 90 days. — [Bazzite docs: Rollbacks](https://docs.bazzite.gg/Installing_and_Managing_Software/Updates_Rollbacks_and_Rebasing/rolling_back_system_updates/); [Framework KB](https://knowledgebase.frame.work/how-to-manage-bazzite-with-bootc-and-rpm-ostree-SJ8bn4vhke)
- A real 2026 regression shows why rollback matters: Bazzite 43→44 (April 2026) gave black screens for some users, and the fix was `rpm-ostree rollback`. — [ublue-os/bazzite #4763](https://github.com/ublue-os/bazzite/issues/4763)
- ChimeraOS frzr downloads images in the background into a separate read-only btrfs subvolume (`/deployments/chimeraos_<ver>`, via `btrfs receive`) with a systemd-boot entry. /home and /var are separate subvolumes and /etc is an overlay. The user "accept[s] the new update in the SteamUI when you are ready" and it activates on reboot; the old one is deleted after the next boot (rollback is limited). Channels: stable/testing/unstable. Updates can also be deployed from a USB stick labelled FRZR_UPDATE. — [ChimeraOS/frzr](https://github.com/ChimeraOS/frzr); [ChimeraOS Feature Details](https://github.com/ChimeraOS/chimeraos/wiki/Feature-Details)
- Aeon auto-updates the OS (transactional-update.service into a new btrfs snapshot, applied on reboot), Flatpaks and distroboxes. If an update fails, it can return to the previous working state. Software install order: Flatpak > user distrobox > root distrobox > transactional-update last. — [LWN](https://lwn.net/Articles/977987/); [Aeon wiki: Software Installation](https://github.com/AeonDesktop/Project/wiki/Software-Installation); [openSUSE wiki](https://en.opensuse.org/Transactional-update)

### Inferences
- hostd is a mutable Debian box, so full A/B is a big change. Cheaper approximations, from most to least effort:
  - (a) Btrfs root with snapper/grub-btrfs snapshots before each apt upgrade.
  - (b) Treat hostd's own payload (shell, services, config) as a versioned bundle with "current/previous" symlinks and a boot-time health check that reverts if the shell fails to come up N times.
  - (c) Keep apps as Flatpaks, which have their own rollback (`flatpak update --commit=`).
- Copy the update UX: download in the background, apply on the next boot or idle, show "update ready" in the shell, and give a boot-menu fallback entry.
- The first run should be TV-only and need no keyboard. Steps: language/timezone, Wi-Fi via controller (or Ethernet auto), forced update plus reboot, then app logins. The Batocera-style pre-boot config file (Wi-Fi SSID/key on the flashed image's FAT partition) is very cheap to add for hostd.

### Gaps
- I didn't confirm whether SteamOS's first-run Wi-Fi screen supports controller-only navigation with the on-screen keyboard (very likely, given handhelds, but not cited).
- I didn't confirm how many ChimeraOS deployments are retained for rollback in current frzr.

## 4. How users add apps and services; simplest workable model

### Takeaway
The models are a graphical Flatpak store (Bazaar on Bazzite, Discover on SteamOS desktop mode, Flathub via the ChimeraOS web app), a curated named-recipe CLI (`ujust <recipe>` on Bazzite), a curated add-on repo inside the TV UI (LibreELEC add-ons, including Docker and LinuxServer container add-ons), and a LAN web manager (Batocera :1234, ChimeraOS :8844). The simplest workable model for a TV box is a curated catalogue of one-click add-ons, each a Flatpak or container plus a launcher tile, installable from the TV UI or a phone web page.

### Cited Findings
- Bazzite: Bazaar (a Flatpak store) has been the default app store on all images since Bazzite 42 (July 2025). Guidance: Flatpak for GUI apps, `ujust` for system tasks, Distrobox for CLI tools. Example recipes: `ujust update`, `ujust setup-decky`, `ujust setup-boot-windows-steam`. — [Wikipedia: Bazzite](https://en.wikipedia.org/wiki/Bazzite_(operating_system)); [Bazzite post-install docs](https://docs.bazzite.gg/General/Installation_Guide/post-installation/); [shattered.io guide](https://shattered.io/bazzite-setup-guide/) (third-party)
- LibreELEC: no apt or sudo; extensions are Kodi/LibreELEC add-ons only. Docker is installed via Add-ons > Install from repository > LibreELEC Add-ons > Services > Docker. The LinuxServer repo add-on then exposes containers as Kodi add-ons that pull the latest image on Kodi startup, and manual `docker pull` via SSH is also possible. — [LibreELEC wiki: Containers](https://wiki.libreelec.tv/installation/docker); [raspberry.tips](https://raspberry.tips/en/raspi-media-center/libreelec-raspberry-pi-install)
- ChimeraOS: Flathub apps and games are installed via the web app and added to Steam automatically. — [ChimeraOS wiki](https://github.com/ChimeraOS/chimeraos/wiki/Getting-Started)
- Batocera: ROMs, BIOS and media go in through the web UI or Samba share. — [retrohandheldhq](https://retrohandheldhq.com/posts/batocera/)

### Inferences
- hostd already has an addons concept (`deploy/addons/...`). Mapping it to the LibreELEC model gives a curated manifest per add-on: Flatpak ID or container or systemd unit, plus a tile/icon, plus optional settings, plus health check. The menu would offer an "Add-ons" screen to install and remove them from the controller, with the same actions on a LAN web page (pairing code shown on the TV). That is the simplest consistent model and avoids exposing a general package manager.
- A `ujust`-like named-recipe runner (`hostd addon install jupyter`) is the admin or SSH counterpart, and makes recipes testable in CI.

### Gaps
- I didn't research Bazaar's curation or controller-navigability, or whether Discover is usable from a controller on SteamOS.

## 5. Common complaints and what makes them "just work"

### Takeaway
Reviewers credit SteamOS's TV readiness to the integrated stack: suspend/resume, HDMI-CEC, controller wake, a console UI and atomic updates. The persistent complaints are GPU vendor support (Nvidia in gamescope), session-switching bugs on derivative distros, anti-cheat titles, Flatpak/sandbox edge cases, and the friction of non-Steam apps (restart Steam, shortcut IDs, desktop-mode detours).

### Cited Findings
- Steam Machine (launched June 2026, from about $1,049): praised for plug-and-play SteamOS, suspend/resume, HDMI-CEC and Steam Controller wake from sleep. "SteamOS makes the usual PC hassles less frequent rather than abolish them". Anti-cheat titles (Apex, Fortnite) don't run, and PC Gamer criticises price and value. — [PC Gamer review](https://www.pcgamer.com/hardware/gaming-pcs/steam-machine-review-2026/); [Gadget Scout](https://www.gadgetscout.co.uk/articles/steam-machine-review-has-valve-finally-built-the-console.html); [twelftech](https://twelftech.com/blogs/twelf-codex/steam-machine-review-better-alternatives) (the last two are lower-tier outlets; one result describing "SteamOS 4" looked fabricated and was excluded)
- Bazzite and Jovian warn of Nvidia caveats in Gaming Mode. — [Bazzite HTPC docs](https://docs.bazzite.gg/General/Installation_Guide/Installing_Bazzite_for_HTPC_Setups/); [Jovian docs](https://jovian-experiments.github.io/Jovian-NixOS/getting-started.html)
- Session-switch hangs and loops on CachyOS. — [CachyOS #28](https://github.com/CachyOS/gamescope-session/issues/28); [CachyOS-Handheld #129](https://github.com/CachyOS/CachyOS-Handheld/issues/129)
- Sandboxed apps vs gamescope: Sunshine's Flatpak can't use the KMS capture that Gaming Mode requires. — [Lemmy/Bazzite discussion summary](https://lemmy.ml/post/32210270) and Bazzite Sunshine docs (via search summary; not fetched directly)
- Non-Steam friction: restart Steam after adding shortcuts (ChimeraOS, SRM), unstable shortcut IDs, and the boot-animation race when auto-launching Kodi. — [ChimeraOS wiki](https://github.com/ChimeraOS/chimeraos/wiki/Getting-Started); [EmuDeck FAQ](https://manual.emudeck.com/faq/); [Kodi forum](https://forum.kodi.tv/archive/index.php?thread-381473.html=)
- Bazzite's April 2026 major-version update black-screened some machines, and rollback was the remedy. — [bazzite #4763](https://github.com/ublue-os/bazzite/issues/4763)

### Inferences
- What "just works" means for hostd:
  - one UI, controller-only, from boot to game
  - power, sleep and CEC handled by the host, not the sandboxed Steam
  - every app launched through one launcher path that sets focus properly
  - updates that can't brick the box (rollback or health-check revert)
  - a phone/web path for anything that needs typing
- hostd's choice of sway + its own shell sidesteps the gamescope/Nvidia and session-switching bug classes entirely, at the cost of Steam-only features (gamescope FSR/VRR/HDR controls, Steam's per-game performance overlay).

### Gaps
- I didn't fetch Ars Technica, The Verge or GamingOnLinux reviews directly, and found no 2025-2026 Reddit synthesis of complaints. The review claims above rely on PC Gamer plus lower-tier outlets.
