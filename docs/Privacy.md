# Privacy

The integration only talks to the BMCs you add, over your own network. It contacts nothing on the internet, and has
no analytics, tracking or telemetry of any kind.

| Sent to | What is sent | Why | How often |
|---|---|---|---|
| Each server's BMC (the address you entered, UDP port 623) | The BMC user name and a login exchange (IPMI 2.0 RMCP+, so the password itself never crosses the network), then IPMI commands: read the sensors, chassis status, event log, boot device, power reading, fan duty | To show the server's state | Every **Update every** (30 seconds by default); power-on hours and network settings every 10 minutes |
| The same BMC | The command you chose: power, boot device, identify LED, fan mode or duty, clear the event log, restart the BMC | Because you pressed a button or an automation did | Only when used |
| Your local networks' broadcast addresses (UDP port 623) | An ASF presence ping (12 bytes, nothing about you or Home Assistant), and to each BMC that answers, one Get System GUID request without logging in | To offer the BMCs on your network under Discovered | Once Home Assistant has started, then every hour |

Nothing else is contacted. The IPMI code is the integration's own and uses only Python and the cryptography library
Home Assistant already has; neither contacts anything else.

### The Home Lab dashboard

The [Home Lab dashboard](Dashboards-and-Automations.md)'s cards are served by your own Home Assistant from the
integration's folder. They load nothing from other sites (no fonts, scripts, images or libraries) and send nothing
anywhere: everything they show comes from your Home Assistant, and a test checks their files hold no address on
another site. A server's picture must be a path your Home Assistant serves (`/local/...`).

The one thing the dashboard shows that it doesn't choose itself is each app's icon on the Applications tab: that is
the picture TrueNAS Apps gives its update entities (as the update entity shows it everywhere in Home Assistant),
which comes from the app's catalog entry in TrueNAS. For catalog apps that is usually an address on TrueNAS's own
site, so your browser fetches the icon from there, just as it does wherever Home Assistant shows that update entity.
An app with no icon gets a plain app symbol instead.

The dashboard remembers your Cards/List choices in your browser's local storage; they never leave the browser.

### The documentation

The pages here load nothing from other sites, except the README's two My Home Assistant buttons, which are images on
my.home-assistant.io (Home Assistant's own site). Viewing the README on GitHub or in the Marketplace loads them.

## Telemetry

None, anywhere in the project: not in the integration, its library, the dashboard, the tests or CI. Tools whose
telemetry or update checks are on by default are switched off in every workflow, and `tests/test_release.py` fails
if a workflow leaves one out:

| Tool | Status |
|---|---|
| GitHub CLI (`gh`), used by GitHub's release workflow | Telemetry on by default; off with `GH_TELEMETRY=false` and `DO_NOT_TRACK=1`. Its update checks are off too (`GH_NO_UPDATE_NOTIFIER=1`, `GH_NO_EXTENSION_UPDATE_NOTIFIER=1`) |
| pip | Its check for a newer pip is off (`PIP_DISABLE_PIP_VERSION_CHECK=1`). Installing from PyPI sends PyPI a User-Agent (operating system, Python version) that feeds its public download statistics: that is PyPI's server log, not code in this project, and can't be switched off |
| `actions/checkout` on pull requests to a public repository | Sends GitHub a report with no way to turn it off, so the workflows that run on pull requests fetch the code with plain `git` instead |
| hassfest, the HACS action, `actions/setup-python`, ruff | Checked: no telemetry |
| pytest-homeassistant-custom-component and what it installs (Home Assistant, pytest and its plugins) | Checked: the tests run offline, and the test plugin blocks network access |
| Node's test runner (`node --test`) | Checked: no telemetry; no npm packages are used |

## Security

- **Credentials.** The BMC user name and password are stored in Home Assistant's config entry, like every
  integration's credentials. They never appear in the logs, and Download diagnostics leaves out the login, the
  BMC's address and MAC, the system GUID, serial numbers and asset tags, and the dashboard's location and web
  addresses.
- **On the network.** IPMI 2.0 (RMCP+) authenticates the login without sending the password, and protects each
  message's integrity. It is a LAN protocol with no TLS: keep BMCs on a trusted management network or VLAN, never
  reachable from the internet. Use a BMC user with only the rights you need (see
  [Installation](Installation.md#2-get-the-bmc-ready)).
- **Commands.** The integration only sends the standard IPMI commands, and on ASRock Rack boards the fan commands
  documented in [ASRock Rack](ASRock-Rack.md); never an OEM command it doesn't know is safe.
- **Dashboard.** Only administrators can open the Home Lab dashboard and the data behind it. Addresses typed into
  Configure must be `http://` or `https://` web pages; pictures must be served by your Home Assistant.
- **Reporting a vulnerability:** see [SECURITY.md](../SECURITY.md).
