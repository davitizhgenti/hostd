# 0017: Wi-Fi power saving is off

**Context.** On the laptop used as the TV box, the remote's pointer trailed
behind the hand, and videos failed now and then. Pings to it took 200 ms on
average and up to 740, with a strong signal: Linux lets the card sleep between
the router's beacons.

**Decision.** The package turns it off with a udev rule (`iw dev ... set
power_save off`) when a Wi-Fi card appears, and once when it is installed.

**Cost.** A little more power (well under a watt), on a machine that is
plugged in by the TV.
