# 0008: hostd makes only the secrets it shows

**Context.** At first hostd created every `Secret=` of a Quadlet unit with a
random value. Opportunities' `opp-contact` is an e-mail address: a random value
is wrong, and hides that it was never set. Services that systemd starts at boot
also start before hostd could create anything.

**Decision.** `X-Hostd-Secret` names the secrets hostd makes (random, once) and
shows in the menu; it makes them as soon as it sees the file, so they exist
before the next boot. Any other `Secret=` is the user's to create; a missing one
fails the service's start with Podman's own message.

**Cost.** One `podman secret create` by hand for values only a person knows.
