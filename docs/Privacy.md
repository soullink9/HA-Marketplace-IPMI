# Privacy

The integration only talks to the BMCs you add, over your own network (IPMI on UDP port 623). It contacts nothing
on the internet, and has no analytics, tracking or telemetry of any kind.

The BMC login is stored in Home Assistant's config entry, like every integration's credentials. Download diagnostics
leaves out the login, the BMC's address and MAC, the system GUID and serial numbers.

The repository's CI also sends no telemetry: every workflow sets `GH_TELEMETRY=false` and `DO_NOT_TRACK=1`, and a
test fails if one doesn't.
