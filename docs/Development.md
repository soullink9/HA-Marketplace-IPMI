# Development

This page explains how the code fits together. How to check a change and how to release are in
[CONTRIBUTING.md](../CONTRIBUTING.md).

## File structure

```text
README.md                 the front page; CHANGELOG.md, CONTRIBUTING.md, SECURITY.md, CODE_OF_CONDUCT.md beside it
hacs.json                 the Marketplace's file: name and minimum Home Assistant
pyproject.toml            ruff, pytest and mypy settings
requirements-ci.txt       ruff and mypy, pinned by version and hash
requirements_test.txt     the test dependencies, pinned exactly
requirements_types.txt    the Home Assistant mypy checks against (the newest)
docs/                     every other page; docs/images/ has the logo and icon.svg (the icon's source)
scripts/                  install.sh and check.sh (what CI runs), and the release helpers
.gitea/workflows/         tests and releases on Gitea, the main copy (no GitHub needed)
.github/workflows/        GitHub's checks (CI with hassfest, the Marketplace's Validate) and its copy of each release
tests/                    pytest with a real Home Assistant (see Testing)
custom_components/ipmi/
├── __init__.py                 setup and unload, the low-privilege repair issue
├── manifest.json               metadata (no requirements), the DHCP matcher and the version number
├── quality_scale.yaml          every quality scale rule: done, or why it doesn't apply
├── const.py                    option keys, groups, IPMI command numbers, lookup tables
├── rmcp.py                     IPMI 2.0 over the network on asyncio: RMCP+ login (RAKP), the session's encryption
│                               and integrity, retries, and the ASF presence ping discovery uses
├── client.py                   what to ask the BMC, one session per server, and decoding the replies, with:
├── sdr.py sel.py fru.py        sensor records and readings, event log entries, FRU (board and product) data
├── states.py                   the specification's tables: sensor types, units, discrete states and their health
├── discovery.py                the hourly presence ping that offers BMCs under Discovered
├── coordinator.py              one read per update for every entity; runs commands
├── entity.py                   base entities, device info, groups, adding entities as they appear
├── sensor.py binary_sensor.py button.py switch.py select.py number.py event.py
├── config_flow.py              setup, discovery and DHCP, reauth, reconfigure, the Configure form
├── diagnostics.py              Download diagnostics (redacted)
├── dashboard.py                the data behind the Home Lab dashboard: its websocket commands and model
├── app_categories.py           the Applications tab's built-in app categories
├── translations/en.json        every name, label and message
├── icons.json                  entity icons, by translation key
├── brand/                      integration icon (256 and 512 px)
└── LICENSE                     MIT, shipped in the release zip
```

## How an update works

1. Every scan interval (30 s by default), `IpmiCoordinator._async_update_data()` awaits `IpmiClient.read()`. All
   of it is asyncio on Home Assistant's event loop: `rmcp.py` sends UDP datagrams and waits for the answers (1, 1.5
   and 2.5 seconds, then gives up), so nothing blocks and nothing runs in the executor.
2. `read()` sends, in one session: Get Chassis Status; the SDR repository (read again only when Get SDR Repository
   Info changes), then Get Sensor Reading for each sensor the BMC owns, and its thresholds once a session;
   Get SEL Info, and only the entries added since the last read; the boot override; DCMI power; on ASRock Rack
   boards the fan duty (and mode). Every 10 minutes also power-on hours and the BMC's LAN settings.
   A session idle for more than 45 seconds is replaced before use, since BMCs drop idle sessions after about a
   minute.
3. Optional reads go through `_optional()`: a BMC that answers "not supported" (completion codes C1h, C2h, 80h,
   CBh, D3h) isn't asked again; any other failure leaves that value unknown. A BMC that stops answering fails the
   whole update, the session is dropped, and the next update logs in again.
4. Everything is returned as one `BmcData`; every entity reads from it.
5. A wrong login raises `ConfigEntryAuthFailed`, so Home Assistant asks for it again.

## Entities and groups

`entity.async_add_when_present()` takes, per platform, a function of the latest data that returns
`{key: (group, factory)}`. After each update it adds the entities it hasn't seen; an entity whose group the
Configure form hides isn't added, and is removed from the entity registry if it was there. This handles sensors that
only appear once the server is on, and optional features.

- Fixed entities: translation key = description key; unique ID `<server>_<key>`; name in `translations/en.json`,
  icon in `icons.json` (`tests/test_strings.py` checks both).
- BMC sensors: named as the BMC names them; unique ID `<server>_sdr_<slugified name>`; group from the unit or IPMI
  type (`reading_group()`).
- `<server>` is the config entry's unique ID: the system GUID, or `mac-<BMC MAC>` when the GUID is blank.

Unique IDs must never change: entity IDs and history hang on them.

## IPMI references

The commands are in `const.py` with their section of the IPMI 2.0 specification (rev. 1.1). DCMI power reading is
DCMI 1.5 section 6.6.1. The ASRock Rack fan commands are described in [ASRock Rack](ASRock-Rack.md).

## Config entries and IDs

- `entry.data`: host, port, user name, password. `entry.options`: scan interval, groups, and the `dashboard` section.
  The flow's `VERSION` and `MINOR_VERSION` (1.1) describe that shape; a change to it bumps one of them and adds a
  step to `async_migrate_entry` in `__init__.py`, with a test from every older version.
- The config entry's unique ID is the system GUID (or `mac-<BMC MAC>` when the GUID is blank), so a BMC that moves
  to a new address is recognised. Reconfigure refuses an address that answers as a different server.
- Every entity opts in to Home Assistant 2026.11's in-place entity ID change (`async_entity_id_changed` on the base
  entity, and on each class with its own `async_added_to_hass`); `tests/test_entity.py` checks the rule.

## The Home Lab dashboard

The dashboard's cards live in [their own repository](https://github.com/soullink9/HA-Marketplace-IPMI-Dashboard), installed
separately. `dashboard.py` answers them with two websocket commands: `ipmi/dashboard` (the model) and
`ipmi/dashboard/truenas_url`. Either project can be the newer one on someone's Home Assistant, so add to the model
rather than rename or remove anything in it; `tests/test_dashboard.py` checks the keys the cards read.

## Home Assistant's quality scale

The quality scale's rules are the checklist for reviews. Where IPMI deliberately differs:

| Rule | What IPMI does, and why |
|---|---|
| Parallel updates | 0 for the reading platforms; 1 for buttons, switches, selects and numbers, because a BMC session carries one request at a time, so commands are sent one by one |
| Test coverage | Every config flow path is tested; the BMC is faked (`tests/fake_bmc.py`) rather than recorded, since a recorded IPMI session can't be replayed |
| Discovery | BMCs don't announce themselves, so `discovery.py` asks: an ASF presence ping to each local broadcast address hourly. The flow then reads the GUID without a login, so known servers are skipped (or followed to a new IP) without bothering the user. DHCP (`registered_devices`) follows a known BMC's MAC to a new address |
| Dynamic and stale devices | One device per config entry; deleting the entry removes it, so there's nothing to add or clean up separately |
| Async dependency, inject websession | No dependency at all (`rmcp.py` is the IPMI library), and no HTTP: IPMI is UDP |
| Strict typing | mypy with core's strict settings (`pyproject.toml`), against the newest Home Assistant, in CI |

`custom_components/ipmi/quality_scale.yaml` records every rule, and `tests/test_release.py` checks it lists them all.

## Security trade-offs

- **No TLS, private addresses allowed.** IPMI is a LAN protocol over UDP with no TLS, and BMCs live on private
  networks, so blocking private addresses (as an internet integration would) would make it useless. Instead the docs
  say to keep BMCs on a trusted management network.
- **No redirects to follow.** There are no HTTP requests: the only addresses typed into Configure (BMC web page, Web
  UI) are links the dashboard opens in your browser, checked to be `http://` or `https://` pages.
- **OEM commands.** Only those documented for a make, with their source in `docs/`; ASRock's neighbouring 0x3A 0xDC
  is a factory reset and is never sent.

## Testing

```bash
scripts/install.sh all                  # ruff and the test dependencies
scripts/check.sh all                    # ruff, pytest, and building ipmi.zip
```

The tests run a real Home Assistant (pytest-homeassistant-custom-component) against fake BMCs: `fake_bmc.py` models
an X570D4U-2L2T on BMC 1.35.00 (its sensors, ASRock's fan commands with the 30 to 63 scale and the 8-step limit, no
Get Fan Mode) and a generic board (blank GUID, DCMI, a failed PSU). When a real BMC does something the fakes don't,
add it to the fake and a test for it. `test_rmcp.py` runs the RMCP+ session against pyghmi's test BMC (an
independent implementation) and against a strict in-process BMC for the refusals and retries.

```bash
scripts/install.sh types                # in a separate environment: mypy and the newest Home Assistant
scripts/check.sh types                  # mypy's strict type check
``` [tests/README.md](../tests/README.md) lists what each file checks.

## Tests and releases: the files

| File | What it does |
|---|---|
| `scripts/install.sh` | Installs ruff and mypy (hashed) and, for the tests, requirements_test.txt; for the type check, requirements_types.txt |
| `scripts/check.sh` | ruff, pytest, building the zip, and (`types`) mypy: every check, the same on Gitea, GitHub and by hand |
| `scripts/build_package.py` | Builds `dist/ipmi.zip` byte for byte the same every time, then checks it |
| `scripts/check_package.py` | Checks the zip installs as `custom_components/ipmi/`, at the manifest's version, with the brand icon |
| `scripts/release_notes.py` | Checks the tag against the manifest and CHANGELOG.md, and writes the release notes |
| `scripts/publish_gitea_release.py` | Publishes the release on Gitea through its API |
| `scripts/plan_github_releases.py` | Lists the version tags GitHub has no release for yet |
| `.gitea/workflows/test.yml`, `release.yml` | Gitea: every check on each push; the release on a version tag |
| `.github/workflows/ci.yml`, `validate.yml`, `release.yml` | GitHub: ruff, hassfest, mypy and the tests; the HACS action; the same releases as Gitea |

How to release is in [CONTRIBUTING.md](../CONTRIBUTING.md#releasing).
