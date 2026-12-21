"""Every name, label and icon the integration needs is in translations/en.json and icons.json, and nothing there is
left over; the manifest, the docs and the dashboard's files follow the project's rules. Reads the source.
"""

import json
from pathlib import Path
import re

from custom_components.ipmi import app_categories, const

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "custom_components" / "ipmi"
STRINGS = json.loads((SOURCE / "translations" / "en.json").read_text())
ICONS = json.loads((SOURCE / "icons.json").read_text())
PLATFORMS = ("binary_sensor", "button", "event", "number", "select", "sensor", "switch")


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
        assert used, f"{platform}: found its entities ({len(used)})"
        assert used <= named, f"{platform}: every entity has a name {sorted(used - named) or ''}"
        assert used <= iconed, f"{platform}: every entity has an icon {sorted(used - iconed) or ''}"
        assert named <= used and iconed <= used, (
            f"{platform}: no unused names or icons {sorted((named | iconed) - used) or ''}"
        )
        for key, entry in STRINGS["entity"].get(platform, {}).items():
            assert bool(entry.get("name")), f"{platform}.{key}: name not empty"


def test_states():
    """Every option and state shown has a label."""
    entity = STRINGS["entity"]
    assert set(entity["sensor"]["health"]["state"]) == set(const.HEALTH_STATES), "Health: every state has a label"
    event_types = entity["event"]["event_log"]["state_attributes"]["event_type"]["state"]
    assert set(event_types) == set(const.HEALTH_STATES), "Event log: every event type has a label"
    assert set(entity["select"]["power_restore_policy"]["state"]) == set(const.RESTORE_POLICIES.values()), (
        "After a power cut: every option has a label"
    )
    assert set(entity["select"]["boot_device"]["state"]) == set(const.BOOT_DEVICES), "Next boot device: every option"
    assert set(const.BOOT_DEVICE_NAMES.values()) <= set(const.BOOT_DEVICES), (
        "every boot device the BMC can report maps to an option"
    )
    assert set(entity["select"]["fan_mode"]["state"]) == {"auto", "manual"}, "Fan mode: both options"
    assert set(STRINGS["selector"]["groups"]["options"]) == set(const.GROUPS), "Configure form: every group has a label"
    assert const.GROUP_FAN_CONTROL not in const.DEFAULT_GROUPS, "fan control is off until chosen"


def test_forms_and_errors():
    """The setup and Configure forms' fields, and the error messages the code raises."""
    flow = (SOURCE / "config_flow.py").read_text()
    for step in ("user", "discovery_confirm", "reauth_confirm", "reconfigure"):
        assert step in STRINGS["config"]["step"], f"config step {step} has text"
        assert f'step_id="{step}"' in flow, f"config step {step} exists in the flow"
    for field in ("host", "port", "username", "password"):
        assert field in STRINGS["config"]["step"]["user"]["data"], f"setup form: {field} has a label"
    for error in set(re.findall(r'"base": "(\w+)"', flow)):
        assert error in STRINGS["config"]["error"], f"form error {error} has text"
    for reason in set(re.findall(r'reason="(\w+)"', flow)) | {"already_configured", "reauth_successful"}:
        assert reason in STRINGS["config"]["abort"], f"abort reason {reason} has text"
    options = STRINGS["options"]["step"]["init"]["data"]
    assert set(options) == {const.CONF_SCAN_INTERVAL, const.CONF_GROUPS}, "Configure form: every field has a label"
    code = "".join(path.read_text() for path in SOURCE.glob("*.py"))
    used = set(re.findall(r'translation_key="(\w+)"', code))
    known = set(STRINGS["exceptions"]) | set(STRINGS["issues"])
    assert used <= known, f"every error message and repair issue has text {sorted(used - known) or ''}"
    assert set(STRINGS["issues"]) <= used, "no unused repair issues"


def test_manifest():
    """The manifest has what Home Assistant and the Marketplace need, and the library is pinned."""
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    assert manifest["domain"] == const.DOMAIN, "manifest domain matches the code"
    assert all(re.fullmatch(r"[\w.-]+==[\w.]+", req) for req in manifest["requirements"]), "requirements pinned (==)"
    assert manifest["iot_class"] == "local_polling" and manifest["config_flow"], "local polling, set up from the UI"
    hacs = json.loads((ROOT / "hacs.json").read_text())
    assert hacs["homeassistant"] == "2026.11.0", "Marketplace: needs Home Assistant 2026.11"
    assert bool(hacs.get("name")), "Marketplace: hacs.json has a name"
    required = ("domain", "name", "version", "documentation", "issue_tracker", "codeowners")
    assert all(manifest.get(key) for key in required), "Marketplace: the manifest has every key it requires"
    assert re.fullmatch(r"[a-z0-9_-]+", manifest["domain"]) is not None, "Marketplace: the domain is allowed"
    categories = manifest.get("categories", [])
    assert 1 <= len(categories) <= 3 and len(set(categories)) == len(categories), (
        f"Marketplace: one to three categories, no repeats ({categories})"
    )
    assert all(re.fullmatch(r"[a-z_]+(\.[a-z_]+)?", category) for category in categories), (
        "Marketplace: categories are written as Home Assistant's"
    )
    folders = [
        path.name for path in (ROOT / "custom_components").iterdir() if path.is_dir() and path.name != "__pycache__"
    ]
    assert folders == [manifest["domain"]], f"Marketplace: one integration in custom_components/ ({folders})"
    assert (SOURCE / "brand" / "icon.png").is_file(), "Marketplace: brand/icon.png"
    assert manifest["documentation"].endswith("/HA-Marketplace-IPMI"), "Marketplace: documentation is the repository"
    assert manifest["issue_tracker"] == manifest["documentation"] + "/issues", "Marketplace: issues on GitHub"
    # No Markdown file makes a reader's browser load anything from another site, except the README's two My Home
    # Assistant badges, which the project's README layout requires (see docs/Privacy.md)
    badges = {
        "https://my.home-assistant.io/badges/marketplace_repository.svg",
        "https://my.home-assistant.io/badges/config_flow_start.svg",
    }
    for path in sorted(ROOT.glob("**/*.md")):
        if {".git", "venv", ".venv", "node_modules"} & set(path.parts):
            continue
        text = path.read_text()
        found = re.findall(r"!\[[^\]]*\]\((https?://[^)]+)\)|<img[^>]+src=\"(https?://[^\"]+)", text)
        remote = {url for match in found for url in match if url}
        allowed = badges if path == ROOT / "README.md" else set()
        assert remote <= allowed, f"{path.relative_to(ROOT)}: no remote images ({sorted(remote - allowed)})"
    readme = (ROOT / "README.md").read_text()
    assert "repository=HA-Marketplace-IPMI&category=integration" in readme and "domain=ipmi" in readme, (
        "README: Marketplace and setup buttons point here"
    )
    assert "my.home-assistant.io/redirect/marketplace_repository/" in readme, (
        "README: the Marketplace badge, not hacs_repository"
    )


def test_dashboard_files():
    """The Home Lab dashboard's files load nothing from the internet and send nothing anywhere."""
    frontend = SOURCE / "frontend"
    files = sorted(path for path in frontend.iterdir() if path.is_file())
    assert [path.name for path in files] == ["ipmi-dashboard.js", "ipmi-helpers.js", "server.svg"], (
        f"dashboard files ({[path.name for path in files]})"
    )
    for path in files:
        text = path.read_text()
        # The SVG namespace is a name, not something a browser fetches
        urls = [
            url
            for url in re.findall(r"(?:https?:)?//[\w.-]+\.[a-z]{2,}[^\s\"'`)]*", text)
            if "www.w3.org/2000/svg" not in url
        ]
        assert not urls, f"{path.name}: no addresses on other sites ({urls or 'none'})"
    for name in ("ipmi-dashboard.js", "ipmi-helpers.js"):
        code = (frontend / name).read_text()
        for needle in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket(", "<script", "@import"):
            assert needle not in code, f"{name}: doesn't use {needle}"
    script = (frontend / "ipmi-dashboard.js").read_text()
    # The only module it loads is its own helpers, from the same folder
    assert re.findall(r"import\(`([^`$]*)", script) == ["./ipmi-helpers.js"], (
        "ipmi-dashboard.js imports only its helpers"
    )
    assert "import(" not in (frontend / "ipmi-helpers.js").read_text()
    assert "require_admin: true" in script, "the dashboard is created for admins only"
    # A redraw updates the cards in place; rebuilding them restarts the history charts and reloads every icon
    assert "shadowRoot.innerHTML =" not in script, "ipmi-dashboard.js: redraws update in place"
    assert "morphChildren(this.shadowRoot" in script, "ipmi-dashboard.js: redraws go through morphChildren"
    # On a phone, a grid column must be able to shrink below its content, or a history graph drawn wider (before the
    # phone turned, say) keeps the column too wide and is cut off at the screen's edge
    assert "grid-template-columns: minmax(0, 1fr); }" in script, "ipmi-dashboard.js: .grid's column can shrink"
    assert ".grid > *, .chart-card { min-width: 0; }" in script, "ipmi-dashboard.js: grid items can shrink"
    assert "minmax(260px" not in script.split(".apphead {")[0], "ipmi-dashboard.js: no fixed-width tiles inline"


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
    assert not other, f"every app on Soul's TrueNAS has a category ({other or 'none left over'})"
    known = [app for _, _, apps in app_categories.CATEGORIES for app in apps]
    listed = [app for apps in app_categories.LISTED.values() for app in apps.split()]
    assert len(known + listed) == len(set(known + listed)), "no app is in two categories"
    assert all(app == app.lower() for app in known + listed), "app names written in lower case"
    assert set(app_categories.LISTED) <= set(app_categories.ICONS), "the list's apps only use the existing categories"
    assert len(listed) > 1000, f"awesome-selfhosted's apps are known ({len(listed)})"
    generic = {"docs", "drop", "task", "wave", "tube", "reader", "bit", "w"}
    assert not generic & set(listed), "generic words aren't app names"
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
        assert app_categories.app_category(app) == category, f"{app}: {category}"
    assert app_categories.app_category("lms-2") == "Other", "a short name only counts as the whole app name"
    assert app_categories.app_category("lms") == "Media", "... and as the whole name it does"
    assert app_categories.app_category("paperless-ngx") == "Productivity", "a known name with a suffix: its category"
    assert app_categories.app_category("Jellyfin_2") == "Media", "case and underscores don't matter"
    assert app_categories.app_category("my-own-app") == "Other", "an unknown app: Other"
    assert all(icon.startswith("mdi:") for icon in app_categories.ICONS.values()), "every category has an icon"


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
    assert not found, f"no web addresses in translations {found or ''}"
    flow = (SOURCE / "config_flow.py").read_text()
    for name in set(re.findall(r"\{(\w+)\}", json.dumps(STRINGS["options"]))):
        assert f'"{name}":' in flow, f"Configure form placeholder {{{name}}} is filled in"
