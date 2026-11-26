# Privacy

The integration only talks to the BMCs you add, over your own network (IPMI on UDP port 623). It contacts nothing
on the internet, and has no analytics, tracking or telemetry of any kind.

The BMC login is stored in Home Assistant's config entry, like every integration's credentials. Download diagnostics
leaves out the login, the BMC's address and MAC, the system GUID and serial numbers.

Its library, [pyghmi](https://opendev.org/x/pyghmi), and what pyghmi needs (cryptography, cffi, pycparser,
python-dateutil, six) have no telemetry either: none of them contacts anything but the BMC.

The documentation loads nothing from other sites (no remote images or badges), so reading it here or in the
Marketplace tells no one you did.

The repository's CI sends no telemetry and makes no update checks: every workflow turns off GitHub CLI's telemetry
and update checks (`GH_TELEMETRY=false`, `GH_NO_UPDATE_NOTIFIER=1`, `GH_NO_EXTENSION_UPDATE_NOTIFIER=1`), pip's
version check (`PIP_DISABLE_PIP_VERSION_CHECK=1`) and sets `DO_NOT_TRACK=1`, and a test fails if one doesn't.
