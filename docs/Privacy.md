# Privacy

The integration only talks to the BMCs you add, over your own network (IPMI on UDP port 623). It contacts nothing
on the internet, and has no analytics, tracking or telemetry of any kind.

The [Home Lab dashboard](Dashboard.md)'s cards are served by your own Home Assistant from the integration's folder.
They load nothing from other sites (no fonts, scripts, images or libraries) and send nothing anywhere: everything
they show comes from your Home Assistant. A test checks that its files hold no address on another site. A server's
picture must be a path your Home Assistant serves (`/local/...`). The one thing it shows that it doesn't choose
itself is each app's icon on the Applications tab: that is the picture TrueNAS Apps gives its update entities (as
the update entity shows it everywhere in Home Assistant), which comes from the app's catalog entry in TrueNAS. For catalog apps that is usually an address on TrueNAS's
own site, so your browser fetches the icon from there, just as it does wherever Home Assistant shows that update
entity. The dashboard shows a plain app symbol instead when an app has no icon.

The BMC login is stored in Home Assistant's config entry, like every integration's credentials. Download diagnostics
leaves out the login, the BMC's address and MAC, the system GUID and serial numbers.

Its library, [pyghmi](https://opendev.org/x/pyghmi), and what pyghmi needs (cryptography, cffi, pycparser,
python-dateutil, six) have no telemetry either: none of them contacts anything but the BMC.

The documentation loads nothing from other sites (no remote images or badges), so reading it here or in the
Marketplace tells no one you did.

The repository's CI sends no telemetry and makes no update checks: every workflow turns off GitHub CLI's telemetry
and update checks (`GH_TELEMETRY=false`, `GH_NO_UPDATE_NOTIFIER=1`, `GH_NO_EXTENSION_UPDATE_NOTIFIER=1`), pip's
version check (`PIP_DISABLE_PIP_VERSION_CHECK=1`) and sets `DO_NOT_TRACK=1`, and a test fails if one doesn't.
