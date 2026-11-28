# Tests

Run everything from the repository root. Each test is a plain Python script, not a pytest suite: it prints what it
checks and exits non-zero if anything failed. The Test workflow runs the first four:

```sh
python3 tests/test_client.py
python3 tests/test_pyghmi.py
python3 tests/test_strings.py
python3 tests/test_release.py
python3 tests/test_home_assistant.py   # needs Home Assistant 2026.11 and its frontend; run before every release
```

| Script | What it checks |
|---|---|
| `test_client.py` | The BMC client against fake BMCs: reading an X570D4U-2L2T and a generic board, the event log, ASRock fan control (scale, steps, the 20 % floor), power and chassis commands, sensor limits, the power draw and asset tag, wrong logins and a BMC that disappears |
| `test_pyghmi.py` | The BMC client with the real pyghmi (the version the manifest pins) against pyghmi's own test BMC, run in its own process on 127.0.0.1: logging in again right after a logout, as Home Assistant does after the config flow and on every reload |
| `test_strings.py` | Every entity has a name and an icon, every option and form field a label, every error message text, and nothing unused; that no Markdown file loads a remote image and the dashboard's files hold no address on another site |
| `test_release.py` | The release scripts in `scripts/`; that every workflow turns telemetry off; that every action, image and tool CI uses is pinned |
| `test_home_assistant.py` | The whole integration in a real Home Assistant: the config flow, every platform's entities and states, commands, the event log entity, the Configure form's groups and dashboard settings, fan control, the energy sensor, the Home Lab dashboard's data, reauthentication, diagnostics |
| `fake_bmc.py` | Not a test: the fake BMCs, behind a stand-in for pyghmi |

CI has no Home Assistant (installing it needs packages built from source), so `test_home_assistant.py` runs by
hand before each release. None of these prove it works with a real BMC: try changes on a real server too.
