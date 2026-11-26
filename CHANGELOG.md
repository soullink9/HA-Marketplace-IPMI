# Changelog

## 0.1.4 (2026-11-26)

Dependencies checked and updated, and a telemetry audit. Nothing changes in how the integration works.

- **No remote images in the docs.** The README's two Home Assistant buttons were images loaded from
  my.home-assistant.io, so anyone viewing the README (on GitHub or in the Marketplace) had their browser fetch them
  from that site. They are now plain links, to the same places.
- [Privacy](docs/Privacy.md) says what was checked: the integration and pyghmi (and what pyghmi needs) contact
  nothing but the BMC.

### Repository

- Every workflow now also turns off update checks: GitHub CLI's for itself and its extensions
  (`GH_NO_UPDATE_NOTIFIER`, `GH_NO_EXTENSION_UPDATE_NOTIFIER`) and pip's for a newer pip
  (`PIP_DISABLE_PIP_VERSION_CHECK`), alongside `GH_TELEMETRY=false` and `DO_NOT_TRACK=1`. `tests/test_release.py`
  checks all five, and `tests/test_strings.py` that no Markdown file loads a remote image.
- The Gitea workflows' container is now `python:3.14-trixie` (Debian 13, the current release) instead of
  `python:3.14-bookworm`, pinned by digest.
- `requirements-ci.txt`: cffi is now 2.0.0, the version Home Assistant 2026.11 pins, so `tests/test_pyghmi.py` tests
  pyghmi with what Home Assistant runs (it was 2.1.1). Everything else was already the latest: pyghmi 1.6.19, ruff
  0.17.6, cryptography 50.0.2, pycparser 3.12, six 1.17.0, actions/checkout 7.0.1, actions/setup-python 7.1.0, and
  the newest hassfest and Marketplace (HACS) actions. python-dateutil stays at 2.9.0.post0: 4.0.0 is out, but Home
  Assistant's cloud library needs one below 3.0.

## 0.1.3 (2026-11-26)

Fixes the GitHub CI workflow. Nothing changes in how the integration works.

### Repository

- GitHub's CI "Tests" job now installs `requirements-ci.txt` before running the tests: `tests/test_pyghmi.py` needs
  the real pyghmi, and that job didn't install it, so it failed with "No module named 'pyghmi'". (The Gitea
  workflows and GitHub's Release workflow already installed it.)
- `tests/test_release.py` checks that every workflow job that runs `test_pyghmi.py` installs `requirements-ci.txt`
  first.

## 0.1.2 (2026-11-26)

Fixes setting up a server failing with "Couldn't read the BMC: unexpected reply from …: TypeError("'<' not supported
between instances of 'float' and 'NoneType'")".

- **Setup no longer fails right after adding a server.** The setup form logs in to check the BMC and logs out, and
  Home Assistant then logs in again to set the server up. pyghmi (the IPMI library) kept the logged-out session and
  handed it to that second login, whose first command then failed inside pyghmi. IPMI now clears that session out
  when it logs out, so the next login (at setup, after a reload, or after a lost connection) starts afresh.
- **One bad sensor no longer hides the rest.** Sensors are read one at a time: a sensor the BMC won't read, or
  whose reading can't be decoded, is skipped (and logged at debug level), and every other sensor still shows. A
  reading that isn't a number shows as unknown instead of failing the update.

### Repository

- `tests/test_pyghmi.py` runs the client with the real pyghmi against pyghmi's own test BMC, and logs in again
  after a logout the way Home Assistant does; it reproduces this failure without the fix. CI runs it, so
  `requirements-ci.txt` now also installs pyghmi (pinned and hashed, at the version the manifest pins).
- `tests/test_client.py` checks a board with a sensor that can't be decoded and one the BMC won't read.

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
