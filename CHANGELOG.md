# Changelog

## 2026.12.21.2

- **Breaking: the Home Lab dashboard is now a separate install**, so you can use IPMI without it. If you use the
  dashboard, install [IPMI Dashboard](https://github.com/soullink9/HA-Marketplace-IPMI-Dashboard) **before** this update,
  then restart and reload your browser: the dashboard you have carries on as it is, with its settings. If you don't
  want it, delete **Home Lab** under **Settings → Dashboards**.
- IPMI no longer adds anything to Home Assistant's pages or creates a dashboard. It keeps the data and the per-server
  settings (**Configure → Home Lab dashboard**) for those who install the dashboard.

### Repository

- `frontend/`, its tests and the dashboard's screenshots moved to the new repository, so the checks no longer need Node
  and the tests no longer need the home-assistant-frontend package. `tests/test_dashboard.py` checks the data keeps
  every key the dashboard reads.

## 2026.12.21

- **The Home Lab dashboard fits a phone.** A history graph drawn wide, for example before the phone was turned
  upright, kept its column that wide, so the Overview's and a server's graphs ran off the right edge with their last
  times and legend cut off. The graphs now shrink to the screen and redraw to fit. On the Applications tab, the
  totals at the top need less room than a phone has: below 700 pixels they show two to a row, under the full-width
  Homelab Applications tile, instead of running off the edge.

### Repository

- `tests/test_strings.py` checks that the dashboard's grids can shrink below their content.
- `requirements_test.txt` pins habluetooth 7.1.2 and bleak 3.0.2, as Home Assistant 2026.10.4 does: habluetooth 10
  made every test fail at setup, which is why the scheduled CI run of 2026-12-21 failed.

## 2026.12.14

- **No more DeviceInfo warnings in the log.** IPMI set the server's manufacturer, model, serial number, firmware
  and MAC address on its device info one field at a time, which Home Assistant now deprecates (device infos are
  dataclasses, and it stops working in 2027.12). It now builds the device info with every field at once. The device
  page shows the same details as before.

### Repository

- `tests/test_entity.py` sets the server up with a device info that fails if a field is set as an item, so this
  is caught on the Home Assistant the tests run on, which doesn't warn yet.

## 2026.12.13

IPMI now meets Home Assistant's Platinum quality scale. Every rule is recorded in
`custom_components/ipmi/quality_scale.yaml`, and the manifest says `"quality_scale": "platinum"`.

- **Its own IPMI code, with nothing to install.** pyghmi is gone. The integration now talks IPMI 2.0 itself
  (`rmcp.py`) on Home Assistant's event loop instead of in worker threads. It uses only Python and the cryptography
  library Home Assistant already ships, so `manifest.json` has no requirements. Logins use cipher suite 17
  (HMAC-SHA256, AES), or 3 on older BMCs. If the BMC won't grant the Administrator role, IPMI falls back to Operator,
  then User. The sensor records are read again only when the BMC says they changed, and only new event log entries
  are read.
- **Finds your servers.** Once Home Assistant has started, and every hour after, IPMI sends an IPMI presence ping to
  your local networks. Each BMC that answers shows up under Discovered, ready to add with its login. If an added
  server's BMC answers at a new IP address, or Home Assistant sees it take one from DHCP, the entry moves with it.
  An entry set up with a host name keeps the name.
- **A repair when the BMC user isn't an Administrator.** The server still works, and the repair says which role the
  BMC gave the user.

### Changes you may notice

- Event log text now comes from IPMI's own tables, for example "CPU Temp: Upper critical going high", with the
  reading and threshold under details. Automations that match the old wording may need updating.
- Event timestamps are now in UTC, corrected for the BMC's clock.
- Sensors that belong to a different controller on the board (not the BMC) are no longer read. pyghmi's extra
  OEM-specific sensors are gone too. The BMC's own sensors keep their entity IDs.

### Repository

- Strict typing: mypy runs with Home Assistant core's strict settings against Home Assistant 2026.12.2. It is a new
  CI job on GitHub and Gitea (`scripts/install.sh types`, `scripts/check.sh types`). mypy and what it installs are
  pinned by hash in `requirements-ci.txt`, and `requirements_types.txt` pins the Home Assistant it checks against.
- `tests/test_rmcp.py` replaces `test_pyghmi.py`. It checks the new session against pyghmi's test BMC (pyghmi is
  now a test dependency only) and against a strict in-process BMC. `test_discovery.py` and `test_decoders.py` are new.
  Coverage is 96%.
- `tests/test_release.py` checks that `quality_scale.yaml` lists every rule.
- The docs cover supported devices, known limitations, discovery and the repair. [Privacy](docs/Privacy.md) lists the
  discovery ping.

## 2026.12.12

Dependency update.

- **pyghmi 1.6.20.** The IPMI library now drops malformed or unexpected packets instead of letting them break its
  network loop, and limits how many half-open sessions it keeps. No CVE is published for either.
- **Update Home Assistant to 2026.12.2.** It's a critical security release that replaces the `orjson` JSON library,
  which has unpatched code-execution flaws. IPMI doesn't use `orjson` itself, but it runs inside Home Assistant.

### Repository

- ruff 0.17.7 (hashes updated) and the Gitea job image `python:3.14-trixie` at its current digest.
- Checked and already current: actions/checkout v7.0.1, actions/setup-python v7.1.0, hassfest and the HACS action
  (newest commits), pytest-homeassistant-custom-component 0.13.375 (still the newest).

## 2026.11.30

- **No more deprecation warning from the Home Lab dashboard.** Home Assistant 2026.11 warns that IPMI "calls
  `device_registry.async_get_device`, which is deprecated" (it stops working in 2027.8). The dashboard now finds each
  server's device with `async_get_device_by_identifier`, within that server's own config entry.

### Repository

- Tests now fail if IPMI calls anything Home Assistant reports as deprecated, so the next one is caught before release.

## 2026.11.29

IPMI now follows the same playbook as its author's other Home Assistant Marketplace integrations: date versions, the same
README layout, and a full test suite in a real Home Assistant on every push. Almost nothing changes in how it works.

- **Versions are now dates.** This release is 2026.11.29, after 0.2.8. The Marketplace offers it as an update as
  usual; a second release on the same day would be 2026.11.29.2.
- **Warnings no longer show as critical on the Home Lab dashboard.** An event log entry for a warning limit ("Upper
  non-critical going high") was labelled Critical because its text contains "critical". It's now a Warning.
- **Renaming an entity's ID keeps it in place.** IPMI's entities take up Home Assistant 2026.11's new way of
  changing an entity ID: the entity is updated rather than removed and added again.
- **Download diagnostics leaves out more.** The board's asset tag and the dashboard settings that say where a server
  is (location, asset tag, BMC web page, Web UI address) are now removed too.

### Repository

- Tests are pytest suites run in a real Home Assistant (pytest-homeassistant-custom-component, pinned in the new
  `requirements_test.txt`), split by platform as the playbook lays out, and run by CI on Gitea and GitHub instead of
  by hand. The dashboard's pure helpers moved to `frontend/ipmi-helpers.js` and have `node --test` tests.
- Shared CI steps live in `scripts/install.sh` and `scripts/check.sh`; every workflow uses bash; pull request
  workflows fetch with plain git instead of `actions/checkout` (which sends a report that can't be turned off).
- Release scripts accept only date version tags (`v2026.11.29`, `v2026.11.29.2`) and make no pre-releases; titles
  are `V<version>`. `requirements-ci.txt` now holds ruff only.
- New: `SECURITY.md`, `docs/How-the-Numbers-Work.md`, `docs/images/icon.svg` (the icon's source). The dashboard page
  is now `docs/Dashboards-and-Automations.md`, with example automations. README, CONTRIBUTING.md, Privacy,
  Development, Installation and Settings follow the playbook's layout; the Code of Conduct is the Contributor
  Covenant 2.1. The README shows the two My Home Assistant buttons as images again, as the layout asks.

## 0.2.8 (2026-11-29)

- **Smooth updates on the Home Lab dashboard.** When a reading changed, every card used to be rebuilt from scratch:
  the history graphs were taken out and put back (so they drew themselves again), and every icon and app picture
  loaded again, which made the page flicker every few seconds. Now only the figures that changed are updated, in
  place. The graphs are left alone and add new points as they come, and icons, pictures, open menus, scroll
  positions and what you're typing in the search box all stay as they are. Apps that move as the CPU, memory or
  network sort changes are moved, not rebuilt.

## 0.2.7 (2026-11-29)

- **Many more apps get a category.** Besides the apps people commonly run on TrueNAS, the Applications tab now knows
  every app on the awesome-selfhosted list (over 1,400 names), so an app you install later lands in its category
  instead of Other. They use the existing categories, by the list's sections: chat, email, wikis, office and the
  like go under Productivity, forges and databases under Development, identity and passwords under Security. Names
  that are everyday words ("docs", "drop", "task") are left out, and a name of three letters or fewer only counts
  as the whole app name, so neither can misfile one of your apps. Also added: Mattermost, Excalidraw, Kasm,
  RustDesk, NetBox and IT Tools, which aren't on the list.

## 0.2.6 (2026-11-29)

- **Home Assistant's integration checks pass again.** Since 0.2.3 they failed because the Configure form's help for
  BMC web page and Web UI had example addresses written into the text, which Home Assistant doesn't allow. The
  examples are now filled in by the form, so the help reads the same. A test now catches an address in the texts
  before release.

## 0.2.5 (2026-11-29)

- **A Web UI button per server.** Configure → Dashboard → Web UI takes the address of the server's own web interface
  (TrueNAS, Proxmox, Unraid...). With one set, the dashboard shows a Web UI button next to Console on the Overview's
  cards and table rows, and on the server's tab (beside Open KVM, and under Quick Links). Without one, there's no
  button.

## 0.2.4 (2026-11-29)

- **The Applications tab shows 12 apps at a time.** With more, the rest scroll inside the Applications box (cards or
  list), so it stays level with the columns beside it instead of running far down the page. The box keeps its place
  when the dashboard refreshes, and the list's header stays at the top while scrolling.

## 0.2.3 (2026-11-29)

- **Server order.** Configure → Dashboard → Position puts the servers in the order you want (1 first, then 2...) on
  the Overview's cards and table and in the tabs; servers without a position come after, by name.
- **Your own BMC web address.** Configure → Dashboard → BMC web page sets where Console and Open KVM go, and the
  device page's link (by default `https://` and the BMC's address).
- **Your own TrueNAS web address.** The Applications tab has a TrueNAS button that opens TrueNAS's web interface, and
  a link button next to it to set the address (by default `https://` and the address TrueNAS Apps connects to).
- **Applications as a list.** A Cards/List switch on the Applications tab; the list has one row per app with its
  status, category, CPU, RAM, network, Start/Stop, Logs and the ⋮ menu. Your browser remembers the choice, and the
  Overview's Cards/Table choice too.

## 0.2.2 (2026-11-28)

- **App categories on the Applications tab**, as in the concept: a Categories list on the left (Media, Games,
  Productivity, Development, Home Automation, AI, Networking, Security, Storage, Monitoring, Other) with how many
  apps each has; pick one to see only those apps. The categories are built in (`app_categories.py`), by TrueNAS app
  name, covering about 150 common apps, so there's nothing to set up and no change to TrueNAS Apps; an unknown app is
  under Other. `tests/test_strings.py` checks that every app on Soul's TrueNAS has a category.

## 0.2.1 (2026-11-28)

- **Hidden entities show on the Home Lab dashboard.** Hiding IPMI's or TrueNAS Apps' entities in Home Assistant, to
  keep them off its automatic dashboards, also took them off the Home Lab dashboard, which then couldn't find the
  servers' sensors and controls or the apps. Now only disabled entities (which have no state) and groups hidden in
  Configure are left out. `tests/test_home_assistant.py` checks it with every entity hidden.

## 0.2.0 (2026-11-28)

The Home Lab dashboard ([#1](https://github.com/soullink9/HA-Marketplace-IPMI/issues/1)). See
[Dashboard](docs/Dashboards-and-Automations.md).

- **A Home Lab dashboard, made for you.** The first time an administrator opens Home Assistant, IPMI adds a *Home
  Lab* dashboard to the sidebar (admins only, since it has the power buttons). An Overview tab with every server, a
  tab per server (Overview, Hardware, Sensors, Event Log, Settings, and Power On/Off/Cycle, Graceful Shutdown and
  Open KVM, each asking first), and with [TrueNAS Apps](https://github.com/soullink9/HA-Marketplace-TrueNAS-Apps)
  1.5.0 or newer an Applications tab: every app with its CPU, memory and network use, Start/Stop, logs, restart,
  recreate and updates. It lays itself out from what exists each time it opens, follows your light/dark setting, and
  is made of IPMI's own cards, served by your Home Assistant: nothing is loaded from the internet. Deleted, it stays
  deleted (add it back under Settings → Dashboards → Add dashboard → Home Lab (IPMI)).
- **Dashboard settings per server** (Configure → Dashboard): leave a server off it, or use your own power, energy or
  uptime sensor, location, asset tag and picture where IPMI can't read them.
- **Power consumption on more boards.** Without a DCMI reading (as on the X570D4U-2L2T), it is now the power
  supplies' input power added up (PSU1 PIN...); the `source` attribute says which. Before, it only existed with DCMI.
- **New Energy sensor** (kWh) from Power consumption, for the Energy dashboard.
- **Sensor limits.** Numeric sensors have the BMC's thresholds as attributes (`upper_critical` and so on); the
  dashboard rates each sensor against them.
- Voltages and currents show two decimals, fans whole RPM: Home Assistant rounded volts to whole numbers, so 3.3 V
  read as 3 V.
- The board's FRU asset tag is read (for the dashboard).

### Repository

- `tests/test_home_assistant.py` now runs Home Assistant with its HTTP server and frontend, and checks the dashboard's
  data and settings. `tests/test_strings.py` checks the dashboard's files hold no address on another site.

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
