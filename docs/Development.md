# Development

This page explains how the code fits together. How to check a change and how to release are in
[CONTRIBUTING.md](../CONTRIBUTING.md).

## File structure

```text
README.md                 the front page; CHANGELOG.md and CONTRIBUTING.md sit next to it
docs/                     every other page
scripts/                  the release helpers both release workflows use
.gitea/workflows/         tests and releases on Gitea, the main copy (no GitHub needed)
.github/workflows/        GitHub's checks (hassfest, the Marketplace's) and its copy of each release
tests/
├── README.md                   what each test checks
├── fake_bmc.py                 fake BMCs behind a stand-in for pyghmi
├── test_client.py              the BMC client against the fake BMCs (CI)
├── test_pyghmi.py              the BMC client with the real pyghmi, against pyghmi's test BMC (CI)
├── test_strings.py             names, labels and icons are all there (CI)
├── test_release.py             the release scripts, telemetry and pinning in the workflows (CI)
└── test_home_assistant.py      the whole integration in a real Home Assistant (before each release)
custom_components/ipmi/
├── __init__.py                 setup and unload
├── manifest.json               metadata, the pyghmi requirement and the version number
├── const.py                    option keys, groups, IPMI command numbers, lookup tables
├── client.py                   talks to the BMC (blocking; runs in the executor) and decodes replies
├── coordinator.py              one read per update for every entity; runs commands
├── entity.py                   base entities, device info, groups, adding entities as they appear
├── sensor.py binary_sensor.py button.py switch.py select.py number.py event.py
├── config_flow.py              setup, reauth, reconfigure, the Configure form
├── diagnostics.py              Download diagnostics (redacted)
├── translations/en.json        every name and label
├── icons.json                  entity icons, by translation key
└── brand/                      integration icon
```

## How an update works

1. Every scan interval (30 s by default), `IpmiCoordinator._async_update_data()` runs `IpmiClient.read()` in the
   executor: pyghmi does blocking network I/O.
2. `read()` sends, in one session: Get Chassis Status; a reading for every SDR sensor (`get_sensor_data()`);
   Get SEL Info (and the entries only if the log changed); the boot override; DCMI power; on ASRock Rack boards
   the fan duty (and mode). Every 10 minutes also power-on hours and the BMC's LAN settings.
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

## Testing

```bash
python3 tests/test_client.py
python3 tests/test_pyghmi.py
python3 tests/test_strings.py
python3 tests/test_release.py
python3 tests/test_home_assistant.py   # needs Home Assistant 2026.11 installed
```

`fake_bmc.py` models an X570D4U-2L2T on BMC 1.35.00 (its sensors, ASRock's fan commands with the 30-63 scale and
the 8-step limit, no Get Fan Mode) and a generic board (blank GUID, DCMI, a failed PSU). When a real BMC does
something the fakes don't, add it to the fake and a check for it.

## Tests and releases: the files

The workflows and `scripts/` follow the same layout as the owner's other Marketplace integrations: see
[CONTRIBUTING.md](../CONTRIBUTING.md#releasing).
