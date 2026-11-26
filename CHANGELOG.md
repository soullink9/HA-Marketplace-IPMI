# Changelog

## 0.1.1 (2026-11-26)

Ready for the Home Assistant Marketplace. Nothing changes in how the integration works.

- The README has buttons to open this repository in the Marketplace and to start setting up IPMI, and
  [Installation](docs/Installation.md) explains installing, updating and removing it through the Marketplace,
  including adding it from its link before it's in the default catalog.
- Developer-only links in the README are hidden in the Marketplace.

### Repository

- [CONTRIBUTING.md](CONTRIBUTING.md) lists what the Marketplace requires, where each part lives, and how to submit the
  repository to the default catalog.
- `tests/test_strings.py` checks the Marketplace's file requirements: `hacs.json`, the manifest's required keys and
  categories, one integration folder, the icon, and the README's buttons.

## 0.1.0 (2026-11-26)

Initial release.

- **Set up from the UI**, one entry per server: the BMC's address, port, user name and password. Each server is
  recognised by its system GUID, so the same one can't be added twice and a BMC that moves to a new address keeps
  its entities. Reauthentication when the password changes, and Reconfigure to change the address or login.
- **Every sensor the BMC has**, read from its sensor data records: temperatures, fan speeds, voltages, currents,
  PSU input and output power, and state sensors such as PSU status, chassis intrusion, CPU PROCHOT and THERMTRIP.
  Numbers get Home Assistant's units and device classes; state sensors are problem binary sensors with what the
  BMC asserts in their attributes.
- **Health** (OK, warning, critical, failed) and **Problem**, from every sensor's status, listing what's wrong.
- **Chassis status**: powered on, chassis intrusion, cooling, drive and power faults, power overload and interlock,
  front panel lockout.
- **Power controls**: a Power switch (on, or a graceful shutdown) and Power on, Shut down, Power off (force), Reset
  and Power cycle buttons, plus a diagnostic interrupt (NMI) button for debugging.
- **More controls**: next boot device (BIOS order, network, disk, CD/DVD, USB, BIOS setup), what to do after a
  power cut, the identify LED, and restarting the BMC.
- **Event log**: Last event, its time, the number of entries, an Event log entity that fires for each new entry
  (for automations), and a Clear event log button.
- **BMC details**: BMC firmware and BIOS version, the BMC's IP and MAC address, power-on hours, and DCMI power
  consumption where the BMC measures it.
- **ASRock Rack fan control** (for example the X570D4U-2L2T): the duty each fan header runs at, and, when turned
  on in the Configure form, a Fan mode select (automatic or manual) and a duty control (20-100 %) per fan header.
  See [ASRock Rack](docs/ASRock-Rack.md).
- **Configure form**: how often to read the BMC, and which groups of entities to show (temperatures, fans,
  voltages, power readings, status sensors, chassis status, event log, power controls, advanced controls, BMC
  details, fan control), so a server shows only what you use.
- Download diagnostics, with the login, addresses and serial numbers removed.

### Repository

- Gitea is the main copy: its runner checks every push and publishes releases (`.gitea/workflows/`), with GitHub's
  copy publishing the same releases for the Marketplace. Every action is pinned to a commit SHA, the Gitea job
  image to a digest, and `ruff` to a version and hashes. Every workflow sets `GH_TELEMETRY=false` and
  `DO_NOT_TRACK=1`, and `tests/test_release.py` fails if one doesn't, or if anything it uses isn't pinned.
- Tests against fake BMCs (an X570D4U-2L2T on BMC 1.35.00 and a generic board): the client in CI, and the whole
  integration in a real Home Assistant 2026.11 before each release.
