"""Every name, label and icon the integration needs is in translations/en.json and icons.json, and nothing there is
left over. Reads the source, so it needs no Home Assistant.

Run:  python3 tests/test_strings.py   (prints PASS/FAIL per check, exits non-zero if any failed)
"""

import json
from pathlib import Path
import re
import sys
import types

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "custom_components" / "ipmi"
for name, path in (("custom_components", ROOT / "custom_components"), ("custom_components.ipmi", SOURCE)):
    package = types.ModuleType(name)
    package.__path__ = [str(path)]
    sys.modules[name] = package
from custom_components.ipmi import app_categories, const  # noqa: E402

FAILURES = []
STRINGS = json.loads((SOURCE / "translations" / "en.json").read_text())
ICONS = json.loads((SOURCE / "icons.json").read_text())
PLATFORMS = ("binary_sensor", "button", "event", "number", "select", "sensor", "switch")


def check(ok, message):
    """Print one result and remember failures."""
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        FAILURES.append(message)


def translation_keys(platform):
    """The translation keys a platform's code uses: description keys and keys passed to IpmiEntity."""
    code = (SOURCE / f"{platform}.py").read_text()
    keys = set(re.findall(r'\bkey="(\w+)"', code))
    keys |= set(re.findall(r'super\(\).__init__\(coordinator, "(\w+)"\)', code))
    return keys


def test_entities():
    """Each entity's name and icon, and nothing unused."""
    for platform in PLATFORMS:
        used = translation_keys(platform)
        named = set(STRINGS["entity"].get(platform, {}))
        iconed = set(ICONS["entity"].get(platform, {}))
        check(used, f"{platform}: found its entities ({len(used)})")
        check(used <= named, f"{platform}: every entity has a name {sorted(used - named) or ''}")
        check(used <= iconed, f"{platform}: every entity has an icon {sorted(used - iconed) or ''}")
        check(
            named <= used and iconed <= used,
            f"{platform}: no unused names or icons {sorted((named | iconed) - used) or ''}",
        )
        for key, entry in STRINGS["entity"].get(platform, {}).items():
            check(bool(entry.get("name")), f"{platform}.{key}: name not empty")


def test_states():
    """Every option and state shown has a label."""
    entity = STRINGS["entity"]
    check(set(entity["sensor"]["health"]["state"]) == set(const.HEALTH_STATES), "Health: every state has a label")
    event_types = entity["event"]["event_log"]["state_attributes"]["event_type"]["state"]
    check(set(event_types) == set(const.HEALTH_STATES), "Event log: every event type has a label")
    check(
        set(entity["select"]["power_restore_policy"]["state"]) == set(const.RESTORE_POLICIES.values()),
        "After a power cut: every option has a label",
    )
    check(set(entity["select"]["boot_device"]["state"]) == set(const.BOOT_DEVICES), "Next boot device: every option")
    check(
        set(const.BOOT_DEVICE_NAMES.values()) <= set(const.BOOT_DEVICES),
        "every boot device pyghmi reports maps to an option",
    )
    check(set(entity["select"]["fan_mode"]["state"]) == {"auto", "manual"}, "Fan mode: both options")
    check(set(STRINGS["selector"]["groups"]["options"]) == set(const.GROUPS), "Configure form: every group has a label")
    check(const.GROUP_FAN_CONTROL not in const.DEFAULT_GROUPS, "fan control is off until chosen")


def test_forms_and_errors():
    """The setup and Configure forms' fields, and the error messages the code raises."""
    flow = (SOURCE / "config_flow.py").read_text()
    for step in ("user", "reauth_confirm", "reconfigure"):
        check(step in STRINGS["config"]["step"], f"config step {step} has text")
        check(f'step_id="{step}"' in flow, f"config step {step} exists in the flow")
    for field in ("host", "port", "username", "password"):
        check(field in STRINGS["config"]["step"]["user"]["data"], f"setup form: {field} has a label")
    for error in set(re.findall(r'"base": "(\w+)"', flow)):
        check(error in STRINGS["config"]["error"], f"form error {error} has text")
    for reason in set(re.findall(r'reason="(\w+)"', flow)) | {"already_configured", "reauth_successful"}:
        check(reason in STRINGS["config"]["abort"], f"abort reason {reason} has text")
    options = STRINGS["options"]["step"]["init"]["data"]
    check(set(options) == {const.CONF_SCAN_INTERVAL, const.CONF_GROUPS}, "Configure form: every field has a label")
    code = "".join(path.read_text() for path in SOURCE.glob("*.py"))
    used = set(re.findall(r'translation_key="(\w+)"', code))
    check(
        used <= set(STRINGS["exceptions"]),
        f"every error message raised has text {sorted(used - set(STRINGS['exceptions'])) or ''}",
    )


def test_manifest():
    """The manifest has what Home Assistant and the Marketplace need, and the library is pinned."""
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    check(manifest["domain"] == const.DOMAIN, "manifest domain matches the code")
    check(all(re.fullmatch(r"[\w.-]+==[\w.]+", req) for req in manifest["requirements"]), "requirements pinned (==)")
    check(manifest["iot_class"] == "local_polling" and manifest["config_flow"], "local polling, set up from the UI")
    hacs = json.loads((ROOT / "hacs.json").read_text())
    check(hacs["homeassistant"] == "2026.11.0", "Marketplace: needs Home Assistant 2026.11")
    check(bool(hacs.get("name")), "Marketplace: hacs.json has a name")
    required = ("domain", "name", "version", "documentation", "issue_tracker", "codeowners")
    check(all(manifest.get(key) for key in required), "Marketplace: the manifest has every key it requires")
    check(re.fullmatch(r"[a-z0-9_-]+", manifest["domain"]) is not None, "Marketplace: the domain is allowed")
    categories = manifest.get("categories", [])
    check(
        1 <= len(categories) <= 3 and len(set(categories)) == len(categories),
        f"Marketplace: one to three categories, no repeats ({categories})",
    )
    check(
        all(re.fullmatch(r"[a-z_]+(\.[a-z_]+)?", category) for category in categories),
        "Marketplace: categories are written as Home Assistant's",
    )
    folders = [
        path.name for path in (ROOT / "custom_components").iterdir() if path.is_dir() and path.name != "__pycache__"
    ]
    check(folders == [manifest["domain"]], f"Marketplace: one integration in custom_components/ ({folders})")
    check((SOURCE / "brand" / "icon.png").is_file(), "Marketplace: brand/icon.png")
    check(manifest["documentation"].endswith("/HA-Marketplace-IPMI"), "Marketplace: documentation is the repository")
    check(manifest["issue_tracker"] == manifest["documentation"] + "/issues", "Marketplace: issues on GitHub")
    # No telemetry: no Markdown file makes a reader's browser load anything from another site
    for path in sorted(ROOT.glob("**/*.md")):
        if ".git" in path.parts or "venv" in path.parts:
            continue
        text = path.read_text()
        remote = re.findall(r"!\[[^\]]*\]\((https?://[^)]+)\)|<img[^>]+src=\"(https?://[^\"]+)", text)
        check(not remote, f"{path.relative_to(ROOT)}: no remote images ({remote or 'none'})")
    readme = (ROOT / "README.md").read_text()
    check(
        "repository=HA-Marketplace-IPMI&category=integration" in readme and "domain=ipmi" in readme,
        "README: Marketplace and setup buttons point here",
    )
    check(
        readme.count("ha-marketplace:exclude-start") == readme.count("ha-marketplace:exclude-end"),
        "README: GitHub-only sections are closed",
    )


def test_dashboard_files():
    """The Home Lab dashboard's files load nothing from the internet and send nothing anywhere."""
    frontend = SOURCE / "frontend"
    files = sorted(path for path in frontend.iterdir() if path.is_file())
    check(
        [path.name for path in files] == ["ipmi-dashboard.js", "server.svg"],
        f"dashboard files ({[path.name for path in files]})",
    )
    for path in files:
        text = path.read_text()
        # The SVG namespace is a name, not something a browser fetches
        urls = [
            url
            for url in re.findall(r"(?:https?:)?//[\w.-]+\.[a-z]{2,}[^\s\"'`)]*", text)
            if "www.w3.org/2000/svg" not in url
        ]
        check(not urls, f"{path.name}: no addresses on other sites ({urls or 'none'})")
    script = (frontend / "ipmi-dashboard.js").read_text()
    for needle in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket(", "import(", "<script", "@import"):
        check(needle not in script, f"ipmi-dashboard.js: doesn't use {needle}")
    check("require_admin: true" in script, "the dashboard is created for admins only")
    # A redraw updates the cards in place; rebuilding them restarts the history charts and reloads every icon
    check("shadowRoot.innerHTML =" not in script, "ipmi-dashboard.js: redraws update in place")
    check("morphChildren(this.shadowRoot" in script, "ipmi-dashboard.js: redraws go through morphChildren")


def test_app_categories():
    """The Applications tab's built-in categories: Soul's apps each have one, other names go under Other."""
    soul = [
        "arr-dashboard",
        "authentik",
        "bill-fetcher",
        "cloudflared",
        "code-server",
        "firefox",
        "freshrss",
        "gitea",
        "gitea-watcher",
        "gluetun",
        "grimmory",
        "home-assistant",
        "immich",
        "jellyfin",
        "lidarr",
        "linkwarden",
        "minecraft-crafty",
        "music-assistant",
        "nextcloud",
        "ollama",
        "paperless",
        "pinchflat",
        "prowlarr",
        "qbittorrent",
        "radarr",
        "radicale",
        "read-me-a-book",
        "recipes",
        "romm",
        "searxng",
        "sonarr",
        "sure-finance",
        "traefik",
        "trilium",
        "TrueNAS",
        "truenas-backup",
        "twitch-multiview",
        "vaultwarden",
        "wyoming-protocol",
        "zigbee-server",
    ]
    other = [app for app in soul if app_categories.app_category(app) == app_categories.OTHER]
    check(not other, f"every app on Soul's TrueNAS has a category ({other or 'none left over'})")
    known = [app for _, _, apps in app_categories.CATEGORIES for app in apps]
    listed = [app for apps in app_categories.LISTED.values() for app in apps.split()]
    check(len(known + listed) == len(set(known + listed)), "no app is in two categories")
    check(all(app == app.lower() for app in known + listed), "app names written in lower case")
    check(set(app_categories.LISTED) <= set(app_categories.ICONS), "the list's apps only use the existing categories")
    check(len(listed) > 1000, f"awesome-selfhosted's apps are known ({len(listed)})")
    generic = {"docs", "drop", "task", "wave", "tube", "reader", "bit", "w"}
    check(not generic & set(listed), "generic words aren't app names")
    for app, category in (
        ("mattermost", "Productivity"),
        ("rocketchat", "Productivity"),
        ("navidrome", "Media"),
        ("frigate", "Home Automation"),
        ("open-webui", "AI"),
        ("forgejo", "Development"),
        ("seafile", "Storage"),
        ("headscale", "Networking"),
        ("passbolt", "Security"),
        ("umami", "Monitoring"),
        ("luanti", "Games"),
    ):
        check(app_categories.app_category(app) == category, f"{app}: {category}")
    check(app_categories.app_category("lms-2") == "Other", "a short name only counts as the whole app name")
    check(app_categories.app_category("lms") == "Media", "... and as the whole name it does")
    check(app_categories.app_category("paperless-ngx") == "Productivity", "a known name with a suffix: its category")
    check(app_categories.app_category("Jellyfin_2") == "Media", "case and underscores don't matter")
    check(app_categories.app_category("my-own-app") == "Other", "an unknown app: Other")
    check(all(icon.startswith("mdi:") for icon in app_categories.ICONS.values()), "every category has an icon")


# hassfest's rule (script/hassfest/translations.py): no web addresses in translations, use placeholders
RE_URL = re.compile(
    r"(((ftp|ftps|scp|http|https|mqtt|mqtts|socket|socks5):\/\/|www\.)"
    r"[a-z0-9]+([\-\.]{1}[a-z0-9]+)*\.[a-z]{2,5}(:[0-9]{1,5})?(\/.*)?)",
    re.IGNORECASE,
)


def strings(node, path=""):
    """Every text in a translations tree, with where it is."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from strings(value, f"{path}.{key}" if path else key)
    else:
        yield path, node


def test_no_urls_in_translations():
    """hassfest fails an integration whose texts contain a web address."""
    found = [path for path, text in strings(STRINGS) if RE_URL.search(text)]
    check(not found, f"no web addresses in translations {found or ''}")
    flow = (SOURCE / "config_flow.py").read_text()
    for name in set(re.findall(r"\{(\w+)\}", json.dumps(STRINGS["options"]))):
        check(f'"{name}":' in flow, f"Configure form placeholder {{{name}}} is filled in")


if __name__ == "__main__":
    test_entities()
    test_states()
    test_forms_and_errors()
    test_manifest()
    test_dashboard_files()
    test_app_categories()
    test_no_urls_in_translations()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        sys.exit(1)
    print("All checks passed.")
