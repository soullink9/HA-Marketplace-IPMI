# Tests

pytest, with a real Home Assistant in the test process (pytest-homeassistant-custom-component), against fake BMCs;
plus Node's own test runner for the dashboard's helpers. Nothing touches the network. From the repository root, in a
Python 3.14 environment:

```sh
scripts/install.sh all     # requirements-ci.txt (ruff), requirements_test.txt, and Node if missing
scripts/check.sh all       # ruff, pytest, node --test tests/frontend/*.test.mjs, building ipmi.zip
```

Or just `pytest`, or `pytest tests/test_sensor.py`. `requirements_test.txt` says which Home Assistant the tests run on.

| File | What it checks |
|---|---|
| `conftest.py` | Not a test: custom integrations on, sessions pointed at the fake BMCs, discovery's ping finding nothing (unless a test adds a BMC), a set-up X570D4U-2L2T |
| `fake_bmc.py` | Not a test: the fake BMCs (an X570D4U-2L2T on BMC 1.35.00, and a generic IPMI 2.0 board), answering the IPMI commands byte for byte |
| `test_init.py` | Setup and unload (logging out), an unreachable BMC (retried), a refused login (reauthentication), a BMC that stops answering, the Configure form's groups, the repair issue for a user below Administrator |
| `test_config_flow.py` | Adding a server and every error, the same server twice or at a new address, reauthentication, reconfigure (and refusing another server), the Configure form's errors |
| `test_discovery.py` | The hourly scan offering what answers, adding a found server (with or without a GUID), skipping known and ignored servers, following a BMC to a new IP (scan and DHCP) but not replacing a host name |
| `test_sensor.py` | The BMC's sensors with units and limits, health, power and energy, a powered-off server, another make (DCMI, a failed PSU, CFM) |
| `test_binary_sensor.py` | Powered on, Problem, chassis intrusion and the state sensors |
| `test_button.py` | Shut down, a refused power cycle with the BMC's reason, Clear event log |
| `test_switch.py` | The power switch and the identify LED |
| `test_select.py` | Next boot device, after a power cut, fan mode |
| `test_number.py` | A fan header's duty control on the X570D4U's raw scale |
| `test_event.py` | A new event log entry fires the Event log entity |
| `test_entity.py` | Every entity class opts in to Home Assistant 2026.11's in-place entity ID change |
| `test_diagnostics.py` | Diagnostics have the readings, and nothing in `TO_REDACT` survives |
| `test_dashboard.py` | The Home Lab dashboard's model, hidden entities, its per-server settings, the websocket command |
| `test_client.py` | The BMC client: reading both boards, the event log, ASRock fan control (scale, steps, the 20 % floor), power and chassis commands, limits, wrong logins, a BMC that disappears |
| `test_decoders.py` | Sensor records (full, compact, shared), conversions and readings, thresholds, event log entries (threshold, discrete, OEM), FRU headers, the state tables |
| `test_rmcp.py` | The RMCP+ session against pyghmi's test BMC (a separate process on 127.0.0.1, both cipher suites, a wrong password), against a strict in-process BMC (fallbacks, refusals, a bad RAKP 4, a lost reply), the packet helpers, and the presence ping |
| `test_strings.py` | Every entity has a name and icon, every option and error has text, nothing unused, no URL in translations; the manifest; no remote images in the docs (except the README's two badges); the dashboard's files load nothing from other sites |
| `test_release.py` | The release scripts (against a fake Gitea), the date version and tag pattern, the minimum Home Assistant everywhere, the workflows' rules, pinning, and no telemetry |
| `frontend/ipmi-helpers.test.mjs` | The dashboard's formatting and status helpers |

None of these prove it works with a real BMC: try changes on a real server too.
