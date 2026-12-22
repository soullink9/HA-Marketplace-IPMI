# Installation

**Needs:** Home Assistant 2026.11 or newer, and a network path from Home Assistant to each server's BMC (UDP port
623). Nothing on the internet is needed once it's installed.

IPMI follows the latest Home Assistant release only, and each release says in the Marketplace which Home Assistant
it needs, so the Marketplace never offers you one your Home Assistant can't run.

## 1. Install the integration

### From the Marketplace

Open **Settings → Marketplace**, search for **IPMI** and install it. The first install needs no restart. Updates
show up under **Settings → Updates**; each update needs a restart, which the Marketplace offers as a repair.

If it isn't listed yet, add it from its link instead:
[open this repository in the Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=soullink9&repository=HA-Marketplace-IPMI&category=integration),
or add `https://github.com/soullink9/HA-Marketplace-IPMI` as a repository of type Integration. Adding from a link
needs Home Assistant to be connected to GitHub.

### By hand

Download `ipmi.zip` from the latest release, unzip it into `/config/custom_components/` (you get
`/config/custom_components/ipmi/manifest.json`), and restart Home Assistant. To update, replace the whole folder with
the new version and restart.

There's nothing else to install: the integration talks IPMI itself.

## 2. Get the BMC ready

Home Assistant talks to the BMC over the network with IPMI 2.0 (RMCP+, what `ipmitool` calls the `lanplus`
interface) on UDP port 623.

- The BMC needs an address Home Assistant can reach. Give it a fixed address (or a DHCP reservation).
- **IPMI over LAN must be on.** On ASRock Rack boards it is on by default; check the BMC web page under
  **Settings → Services** (or the BIOS's **Server Mgmt** page). On other makes it may be called "IPMI over LAN" or
  "RMCP+".
- **Make a user for Home Assistant** rather than using the BMC's admin account:
  - **Administrator** can use everything, including fan control, the boot device and restarting the BMC.
  - **Operator** can read everything and use the power controls, boot device and identify LED.
  - **User** can only read.
- If your BMC has a "Kg" key (BMC key) set, this integration can't log in yet: leave it unset.

On the X570D4U-2L2T the BMC shares the 10 GbE port (or uses its own management port, the one marked for IPMI);
either works.

## 3. Add each server

**Settings → Devices & services → Add integration → IPMI**, then:

| Field | What to enter |
|---|---|
| BMC address | The BMC's IP address or host name (not the server's own operating system's) |
| Port | 623, unless you changed it on the BMC |
| User name, Password | The BMC user from step 2 |

Home Assistant logs in, reads the board's details and adds the server as a device named after its board and
address, for example **X570D4U-2L2T (192.168.1.20)**. Repeat for each server.

Each server is recognised by its system GUID: adding the same server again only updates its address. If the
password changes, Home Assistant asks for the new one; to change the address or user, use **⋮ → Reconfigure** on the
integration entry.

**Found for you.** Once Home Assistant has started, and every hour after, the integration sends an IPMI presence
ping to your local networks. Each BMC that answers shows up under **Settings → Devices & services → Discovered**:
choose **Add** and enter its user name and password (port 623 is assumed; add a BMC on another port by hand). Choose
**Ignore** to stop seeing one. A server you've already added isn't offered again; if its BMC answers at a new IP
address (or Home Assistant sees it take one from DHCP), the entry follows it there. An entry set up with a host name
keeps the name.

**Use an Administrator.** If the BMC gives the user a lower role, the server still works, and a repair under
**Settings → System → Repairs** says which controls won't.

Next: [Settings](Settings.md) to choose what each server shows, and, if you'd like a ready-made dashboard,
[IPMI Dashboard](https://github.com/soullink9/HA-Marketplace-IPMI-Dashboard).

## Updating

- **From the Marketplace:** updates show up under **Settings → Updates**. Install it, then restart Home Assistant
  when the Marketplace asks (it offers the restart as a repair). The [changelog](../CHANGELOG.md) says what changed.
- **By hand:** replace the whole `/config/custom_components/ipmi/` folder with the new release's and restart.

Your servers, settings and entities stay as they are. Updating from 2026.12.21 or earlier, the Home Lab dashboard is no
longer built in: see [The Home Lab dashboard](Dashboards-and-Automations.md#the-home-lab-dashboard).

## Removing

1. **Settings → Devices & services → IPMI → ⋮ → Delete** on each server's entry.
2. Remove the integration in the Marketplace (or delete the `custom_components/ipmi` folder) and restart.
