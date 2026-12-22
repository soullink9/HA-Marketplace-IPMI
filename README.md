# Disclosure

This project was primarily created for personal use and for my family. While I may provide updates, they are not guaranteed. However, if you've stumbled upon this and find it interesting, feel free to download and use it. I had a great time building this and hope you enjoy it.

Note: Built with the assistance of Claude.ai. I'm putting it here now so you don't have to hunt for it below.

<p align="center">
  <img src="docs/images/logo.png" alt="soullink9 logo" width="200">
</p>

# Intelligent Platform Management Interface (IPMI)

Monitor and control your servers from Home Assistant through their BMC, the management controller built into server
motherboards. It works with any board that speaks IPMI 2.0 over the network, and has extra support for ASRock Rack
boards. Built for home labs: it was made for, and tested with, an ASRock Rack X570D4U-2L2T on BMC 1.35.00.

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=soullink9&repository=HA-Marketplace-IPMI&category=integration)

[![Open your Home Assistant instance and start setting up IPMI.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ipmi)

- **Every sensor the board has**: temperatures (CPU, board, chipset, memory, power supply), fan speeds, voltage
  rails, power supply readings, and the BMC's state sensors such as AC lost, chassis intrusion, PROCHOT and THERMTRIP.
- **Health at a glance**: a Health sensor (ok, warning, critical or failed) and a Problem sensor that turns on when
  anything is wrong, with the reason.
- **Power controls**: a Power switch, and Power on, Shut down, Power off, Reset and Power cycle buttons.
- **Power and energy**: the server's power draw and an Energy sensor you can add to Home Assistant's Energy dashboard.
- **The event log**: the last event, an Event log entity that fires for each new entry (for automations), and a
  Clear event log button.
- **Advanced controls**: the next boot device, what to do after a power cut, the identify LED, and restarting the BMC.
- **Fan control on ASRock Rack boards**: fan mode and a duty control for each fan header, off until you choose it.
- **An optional Home Lab dashboard**: every server at a glance, a tab per server, and your TrueNAS apps. It's a
  separate install, so take it or leave it: [get the dashboard](#the-home-lab-dashboard).
- **Finds your servers**: BMCs on your network show up under Discovered, and a server whose BMC gets a new address
  from DHCP is followed there.
- Setup and settings are done entirely in the UI, with no YAML, API keys or extra packages: the integration talks
  IPMI itself, with nothing to install.

Each server appears as a device named after its board, with every entity on it, ready for dashboards, automations
and notifications. Choose which groups of entities to show in **Configure**. This is a hobby project: commands go
straight to your servers' BMCs, so try the power buttons and fan control on a server where an unexpected shutdown
does no harm before you rely on them.

## The Home Lab dashboard

Want a ready-made dashboard for your servers? Get
**[IPMI Dashboard](https://github.com/soullink9/HA-Marketplace-IPMI-Dashboard)** from the Marketplace (type
**Dashboard**) or from the **Dashboard cards** tab of
[Gitea Marketplace](https://github.com/soullink9/HA-Marketplace-Gitea_Marketplace), then add it under **Settings →
Dashboards → Add dashboard → Home Lab (IPMI)**. IPMI works fully without it.

**Updating from 2026.12.21 or earlier?** The dashboard used to be built in. Install IPMI Dashboard before you update
IPMI, and the Home Lab dashboard you have carries on as it is.

## Supported devices

Any server whose BMC speaks IPMI 2.0 over the network (RMCP+, cipher suite 17 or 3): ASRock Rack, Supermicro, Dell
iDRAC, HPE iLO, Lenovo XClarity, Gigabyte, Tyan and most other server boards, with the BMC's sensors, event log,
chassis and power controls, boot device and DCMI power reading where the board has them. ASRock Rack boards also get
fan control. Tested on an ASRock Rack X570D4U-2L2T (BMC 1.35.00); other boards are expected to work from the IPMI
specification, but haven't been tried. [Troubleshooting](docs/Troubleshooting.md#known-limitations) lists what isn't
supported.

## Install

**Needs:** Home Assistant 2026.11 or newer.

1. **Download.** Install **IPMI** from the Marketplace (**Settings → Marketplace**), or copy the
   [`custom_components/ipmi`](custom_components/ipmi) folder into `/config/custom_components/` and restart Home
   Assistant.
2. **Add the integration.** First turn on IPMI over LAN on each server's BMC and make a BMC user for Home Assistant
   ([Installation](docs/Installation.md) shows how). Then go to Settings → Devices & services → Add integration →
   **IPMI**, and enter the BMC's address and login. Repeat for each server.
3. **Configure.** Open the integration and choose **Configure** on a server to set how often it's read, which groups
   of entities to show (fan control is off until you turn it on), and what the optional Home Lab dashboard shows for it. The
   [Settings](docs/Settings.md) page explains each option.

## Documentation

The other pages here cover everything else:

| Page | What's in it |
|---|---|
| [Installation](docs/Installation.md) | Getting the BMC ready, installing, adding a server, updating and removing |
| [Settings](docs/Settings.md) | Every option on the Configure form, with its default |
| [Entities](docs/Entities.md) | Every entity, grouped by type, with entity ID examples, units and attributes |
| [Dashboards and Automations](docs/Dashboards-and-Automations.md) | Where to get the Home Lab dashboard, and example automations |
| [How the Numbers Work](docs/How-the-Numbers-Work.md) | Where each value comes from: health, power draw, energy, fan duty |
| [ASRock Rack](docs/ASRock-Rack.md) | Fan control, and what the X570D4U-2L2T's BMC offers |
| [Troubleshooting](docs/Troubleshooting.md) | Debug logging, common questions and known issues |
| [Privacy](docs/Privacy.md) | Exactly what is sent, and to whom; telemetry; security |
| [Development](docs/Development.md) | How the code is laid out and how it works inside |

## Privacy and Security

There are no accounts, API keys or tracking. The integration only talks to the BMCs you add, over your own network
(IPMI on UDP port 623), and contacts nothing on the internet. The BMC login is stored in Home Assistant's config
entry, like every integration's credentials, and never appears in the logs or in Download diagnostics. There is no
telemetry anywhere in the project: the CI workflows also switch off the GitHub CLI's opt-out telemetry. See
[Privacy](docs/Privacy.md) for every request, and [SECURITY.md](SECURITY.md) to report a vulnerability.

## Contributing

Bug reports and pull requests are welcome: [open an issue](https://github.com/soullink9/HA-Marketplace-IPMI/issues/new/choose).
The [Development](docs/Development.md) page explains where things live and how it works inside.

## Credits

The integration talks to BMCs with its own IPMI code, written for this project from the IPMI 2.0 specification. Its
tests check that code against the test BMC of **[pyghmi](https://opendev.org/x/pyghmi)**, OpenStack's IPMI library
(Apache License 2.0), which earlier versions used. The app categories it gives the Home Lab
dashboard include the app names and sections of the **[awesome-selfhosted](https://github.com/awesome-selfhosted/awesome-selfhosted)**
list, licensed under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).

This project is not affiliated with or endorsed by ASRock Rack, the OpenStack project, TrueNAS (iXsystems) or the
awesome-selfhosted project. The icon is original artwork made for this project.

Everything else was written for this project, with help from Claude, Anthropic's AI model.

## License

[MIT License](custom_components/ipmi/LICENSE). You may use, copy, change and share this integration freely, as long as you keep the copyright notice.
