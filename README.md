<p align="center"><img src="docs/images/logo.png" alt="" width="128"></p>

# IPMI for Home Assistant

Monitor and control your servers through their BMC (the IPMI management controller on server motherboards), from
Home Assistant: every temperature, fan, voltage and power sensor the board has, its health and event log, and
buttons to power it on, shut it down, reset or power cycle it. It works with any board that speaks IPMI 2.0 over the
network, and has extra support for ASRock Rack boards (fan control).

Built and tested with an ASRock Rack X570D4U-2L2T (BMC 1.35.00). Needs Home Assistant 2026.11 or newer.

**[Open this repository in your Home Assistant's Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=soullink9&repository=HA-Marketplace-IPMI&category=integration)**
· **[Start setting up IPMI in your Home Assistant](https://my.home-assistant.io/redirect/config_flow_start/?domain=ipmi)**

## What you get

For each server, a device with:

| Group | Entities |
|---|---|
| Always | Powered on, Problem, Health |
| Temperatures | Every temperature sensor (CPU, board, chipset, DIMMs, PSU...) |
| Fans | Every fan speed (RPM), and on ASRock Rack boards each header's duty (%) |
| Voltages | Every voltage rail (12V, 5V, 3.3V, VCPU, VSOC, battery...) |
| Power readings | PSU input/output power, current and voltage; DCMI power consumption where measured |
| Status sensors | PSU status, AC lost, chassis intrusion, CPU PROCHOT and THERMTRIP... as problem sensors |
| Chassis status | Chassis intrusion, cooling, drive and power faults, power overload and interlock, front panel lockout |
| Event log | Last event and its time, the number of entries, an Event log entity for automations, Clear event log |
| Power controls | Power switch (on / graceful shutdown); Power on, Shut down, Power off (force), Reset, Power cycle |
| Advanced controls | Next boot device, what to do after a power cut, Identify LED, NMI, Restart BMC |
| BMC details | BMC firmware, BIOS version, BMC IP and MAC address, power-on hours |
| Fan control (off until chosen) | ASRock Rack: Fan mode (automatic/manual) and a duty control for each fan header |

And a **Home Lab dashboard** (admins only, created for you): every server at a glance, a tab per server with its
power controls, sensors and event log, and your TrueNAS apps when [TrueNAS
Apps](https://github.com/soullink9/HA-Marketplace-TrueNAS-Apps) is set up. It follows your light/dark setting and
loads nothing from the internet. See [Dashboard](docs/Dashboard.md).

![The Home Lab dashboard](docs/images/dashboard-overview.png)

Choose which groups to show in **Configure**; see [Settings](docs/Settings.md). [Entities](docs/Entities.md)
describes each one.

## Install

1. Install from the Marketplace: **Settings → Marketplace**, search for **IPMI** (or use the first link above),
   and install it. Or copy `custom_components/ipmi/` from the latest release's `ipmi.zip` into
   `/config/custom_components/` and restart Home Assistant.
2. Turn on IPMI over LAN on each server's BMC, and make a BMC user for Home Assistant.
3. **Settings → Devices & services → Add integration → IPMI**, and enter the BMC's address and login. Repeat for
   each server.

[Installation](docs/Installation.md) has the details, including the BMC settings.

## Documentation

- [Installation](docs/Installation.md): the BMC's settings, the user to make, adding a server
- [Settings](docs/Settings.md): the Configure form
- [Dashboard](docs/Dashboard.md): the Home Lab dashboard
- [Entities](docs/Entities.md): every entity, what it means, and example automations
- [ASRock Rack](docs/ASRock-Rack.md): fan control, and what the X570D4U-2L2T's BMC offers
- [Troubleshooting](docs/Troubleshooting.md)
- [Privacy](docs/Privacy.md): it only talks to your BMCs
<!-- ha-marketplace:exclude-start -->
- [Development](docs/Development.md) and [CONTRIBUTING.md](CONTRIBUTING.md)
<!-- ha-marketplace:exclude-end -->

## License

MIT. See [LICENSE](LICENSE). It uses [pyghmi](https://opendev.org/x/pyghmi) (Apache 2.0) for IPMI.
