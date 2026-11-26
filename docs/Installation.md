# Installation

## 1. Install the integration

- **From the Marketplace** (Home Assistant 2026.11 and newer): **Settings → Marketplace**, search for **IPMI** and
  install it, then restart Home Assistant.
- **By hand:** download `ipmi.zip` from the latest release, unzip it into `/config/custom_components/` (you get
  `/config/custom_components/ipmi/`), and restart Home Assistant.

Home Assistant installs the one library it needs, [pyghmi](https://opendev.org/x/pyghmi), the first time you add a
server.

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

Next: [Settings](Settings.md) to choose what each server shows.
