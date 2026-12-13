"""The Homelab dashboard: IPMI's own cards, served by Home Assistant from this folder, and what they show.

- frontend/ipmi-dashboard.js holds the cards and a dashboard strategy (custom:ipmi-homelab) that lays the dashboard
  out from whatever exists each time it opens: an Overview tab, one tab per server, and an Applications tab when
  TrueNAS Apps is set up. It's served from /ipmi_dashboard/ and loaded on every page of Home Assistant's own
  frontend; it loads nothing from other sites and sends nothing anywhere.
- The websocket command ipmi/dashboard gives the cards their model: each server's details and its entities sorted
  by what they are (power, temperatures, fans, controls...), and TrueNAS Apps' apps and system entities. Entities
  that are disabled or in a group hidden in Configure aren't in it, so the dashboard shows only what's there.
  Entities hidden in Home Assistant (to keep them off its automatic dashboards) are still in it.
- The dashboard itself (Settings > Dashboards > Home Lab, admins only) is created once, by the frontend the first
  time an admin opens Home Assistant after IPMI is set up, through the same public calls the Dashboards page uses.
  If the user deletes it, it isn't created again.
"""

from pathlib import Path
import re
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration
from homeassistant.util import slugify

from .app_categories import ICONS, ORDER, app_category
from .client import Reading
from .const import (
    CONF_ASSET_TAG,
    CONF_DASHBOARD,
    CONF_ENERGY_ENTITY,
    CONF_LOCATION,
    CONF_ORDER,
    CONF_PICTURE,
    CONF_POWER_ENTITY,
    CONF_SHOW_ON_DASHBOARD,
    CONF_UPTIME_ENTITY,
    CONF_WEB_URL,
    DOMAIN,
    GROUP_CHASSIS,
    GROUP_FANS,
    GROUP_POWER_READINGS,
    GROUP_STATUS_SENSORS,
    GROUP_TEMPERATURES,
    GROUP_VOLTAGES,
)
from .entity import bmc_url, reading_group, server_id, web_address

URL_BASE = "/ipmi_dashboard"
FRONTEND = Path(__file__).parent / "frontend"
STORE_KEY = f"{DOMAIN}.dashboard"
STORE_VERSION = 1
DATA_STORE = f"{DOMAIN}_dashboard_store"
TRUENAS = "truenas_apps"
EVENTS_SHOWN = 20

# Fixed entities by their key (the end of their unique ID), as the dashboard names them
FIXED = {
    "binary_sensor": ("power", "problem"),
    "sensor": (
        "health",
        "power_consumption",
        "energy",
        "last_event",
        "last_event_time",
        "event_log_entries",
        "power_on_hours",
        "bmc_firmware",
        "bios_version",
        "bmc_ip_address",
        "bmc_mac_address",
    ),
    "button": (
        "power_on",
        "shutdown",
        "power_off",
        "reset",
        "power_cycle",
        "diagnostic_interrupt",
        "clear_event_log",
        "reset_bmc",
    ),
    "switch": ("power_switch", "identify"),
    "select": ("power_restore_policy", "boot_device", "fan_mode"),
    "event": ("event_log",),
}
CHASSIS = (
    "chassis_intrusion",
    "cooling_fault",
    "drive_fault",
    "power_fault",
    "power_overload",
    "power_interlock",
    "front_panel_lockout",
)
# Which temperature is the "system" one and which the CPU's, by the BMC's sensor name
CPU_NAMES = re.compile(r"cpu|proc|soc|package|core|tctl", re.IGNORECASE)
SYSTEM_NAMES = re.compile(r"\bmb\b|system|board|ambient|inlet|sys\b|mainboard", re.IGNORECASE)
# TrueNAS Apps' entities by the end of their unique ID (<entry id>_<app>_<kind> for an app's)
APP_KINDS = ("status", "cpu", "memory", "network_rx", "network_tx", "switch", "restart", "recreate", "update")
SYSTEM_KINDS = ("cpu", "memory_usage", "memory_used", "zfs_cache", "update")


async def async_setup_dashboard(hass: HomeAssistant) -> None:
    """Serve the cards, load them on every page, and answer their questions."""
    version = (await async_get_integration(hass, DOMAIN)).version
    await hass.http.async_register_static_paths([StaticPathConfig(URL_BASE, str(FRONTEND), cache_headers=True)])
    add_extra_js_url(hass, f"{URL_BASE}/ipmi-dashboard.js?v={version}")  # the version makes browsers fetch a new one
    store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
    hass.data[DATA_STORE] = (store, await store.async_load() or {})
    websocket_api.async_register_command(hass, ws_dashboard)
    websocket_api.async_register_command(hass, ws_dashboard_created)
    websocket_api.async_register_command(hass, ws_truenas_url)


@websocket_api.require_admin
@websocket_api.websocket_command({"type": "ipmi/dashboard"})
@callback
def ws_dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The dashboard's model (admins only, like the dashboard: it has the power controls)."""
    connection.send_result(msg["id"], dashboard_model(hass))


@websocket_api.require_admin
@websocket_api.websocket_command({"type": "ipmi/dashboard/created", "url_path": str})
@websocket_api.async_response
async def ws_dashboard_created(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The frontend made the dashboard: don't make it again, even if the user deletes it."""
    store, state = hass.data[DATA_STORE]
    state.update({"created": True, "url_path": msg["url_path"]})
    await store.async_save(state)
    connection.send_result(msg["id"], {"created": True})


@websocket_api.require_admin
@websocket_api.websocket_command({"type": "ipmi/dashboard/truenas_url", "entry_id": str, "url": str})
@websocket_api.async_response
async def ws_truenas_url(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Set the address the Applications tab opens TrueNAS's web UI at (empty: TrueNAS Apps' address)."""
    url = msg["url"].strip()
    if url and not web_address(url):
        connection.send_error(msg["id"], "invalid_format", "Enter a web address starting with http:// or https://")
        return
    store, state = hass.data[DATA_STORE]
    urls = state.setdefault("truenas_urls", {})
    if url:
        urls[msg["entry_id"]] = url
    else:
        urls.pop(msg["entry_id"], None)
    await store.async_save(state)
    connection.send_result(msg["id"], {"url": url or None})


@callback
def dashboard_model(hass: HomeAssistant) -> dict[str, Any]:
    """Everything the cards need that isn't in an entity's state."""
    _, state = hass.data.get(DATA_STORE, (None, {}))
    servers = [
        server
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
        and entry.options.get(CONF_DASHBOARD, {}).get(CONF_SHOW_ON_DASHBOARD, True)
        and (server := server_model(hass, entry)) is not None
    ]
    # The order set in Configure (1, 2, 3...), then the others by name
    servers.sort(key=lambda server: (server["order"] or 1000, server["name"].lower()))
    truenas = [
        {**model, "web_url": state.get("truenas_urls", {}).get(entry.entry_id) or _truenas_url(entry)}
        for entry in hass.config_entries.async_entries(TRUENAS)
        if entry.state is ConfigEntryState.LOADED and (model := truenas_model(hass, entry))
    ]
    return {"created": bool(state.get("created")), "servers": servers, "truenas": truenas}


def _truenas_url(entry: Any) -> str | None:
    """TrueNAS's web UI as TrueNAS Apps reaches it: https:// and the address in its setup."""
    host = str(entry.data.get(CONF_HOST) or "").strip()
    return f"https://{host}" if host else None


def _shown(entry: er.RegistryEntry) -> bool:
    """Disabled entities have no state, so they're left out. Hidden ones stay: people hide them to keep them off
    Home Assistant's automatic dashboards, and this dashboard is where they want to see them instead."""
    return entry.disabled_by is None


@callback
def server_model(hass: HomeAssistant, entry: Any) -> dict[str, Any] | None:
    """One server: its details, and its entities sorted by what they are."""
    coordinator = entry.runtime_data
    data, info = coordinator.data, coordinator.client.info
    sid = server_id(coordinator)
    devices = dr.async_get(hass)
    device = devices.async_get_device_by_identifier((DOMAIN, sid), entry.entry_id)
    if device is None:
        return None
    options = entry.options.get(CONF_DASHBOARD, {})
    readings: dict[str, Reading] = {slugify(name): reading for name, reading in (data.readings if data else {}).items()}
    fixed: dict[str, str] = {}
    lists: dict[str, list[dict[str, Any]]] = {
        "temperatures": [],
        "fans": [],
        "voltages": [],
        "power_readings": [],
        "status": [],
        "chassis": [],
        "fan_duty": [],
        "fan_controls": [],
    }
    groups = {
        GROUP_TEMPERATURES: "temperatures",
        GROUP_FANS: "fans",
        GROUP_VOLTAGES: "voltages",
        GROUP_POWER_READINGS: "power_readings",
        GROUP_STATUS_SENSORS: "status",
        GROUP_CHASSIS: "chassis",
    }
    for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if not _shown(item) or not item.unique_id.startswith(f"{sid}_"):
            continue
        key = item.unique_id.removeprefix(f"{sid}_")
        if key.startswith("sdr_"):
            reading = readings.get(key.removeprefix("sdr_"))
            if reading is None:
                continue
            listed = {"entity_id": item.entity_id, "name": reading.name, **reading.thresholds}
            lists[groups.get(reading_group(reading), "status")].append(listed)
        elif key in CHASSIS:
            lists["chassis"].append({"entity_id": item.entity_id, "name": key})
        elif key.startswith("fan_duty_control_"):
            lists["fan_controls"].append({"entity_id": item.entity_id, "name": f"FAN{key.rsplit('_', 1)[1]}"})
        elif key.startswith("fan_duty_"):
            lists["fan_duty"].append({"entity_id": item.entity_id, "name": f"FAN{key.rsplit('_', 1)[1]}"})
        elif key in FIXED.get(item.domain, ()):
            fixed[key] = item.entity_id
    for entities in lists.values():
        entities.sort(key=lambda item: _natural(item["name"]))

    temperatures = lists["temperatures"]
    cpu = next((t for t in temperatures if CPU_NAMES.search(t["name"])), None)
    system = next((t for t in temperatures if SYSTEM_NAMES.search(t["name"]) and t is not cpu), None)
    system = system or next((t for t in temperatures if t is not cpu), None) or cpu

    area = ar.async_get(hass).async_get_area(device.area_id) if device.area_id else None
    host = entry.data[CONF_HOST]
    events = list(reversed(data.sel.events))[:EVENTS_SHOWN] if data and data.sel else []
    return {
        "entry_id": entry.entry_id,
        "device_id": device.id,
        "name": device.name_by_user or device.name or entry.title,
        "host": host,
        "bmc_url": bmc_url(entry),
        "order": options.get(CONF_ORDER),
        "web_url": (options.get(CONF_WEB_URL) or "").strip() or None,
        "online": coordinator.last_update_success,
        "manufacturer": info.manufacturer if info else None,
        "model": info.model if info else None,
        "serial": info.serial if info else None,
        "bmc_firmware": info.bmc_firmware if info else None,
        "bios_version": info.bios_version if info else None,
        "ipmi_version": info.ipmi_version if info else None,
        "ip_address": ((data.ipv4_address if data else None) or host).split("/")[0],
        "mac_address": data.mac_address if data else None,
        "asset_tag": options.get(CONF_ASSET_TAG) or (info.asset_tag if info else None),
        "location": options.get(CONF_LOCATION) or (area.name if area else None),
        "picture": options.get(CONF_PICTURE),
        "entities": {
            **fixed,
            "power_draw": options.get(CONF_POWER_ENTITY) or fixed.get("power_consumption"),
            "energy_total": options.get(CONF_ENERGY_ENTITY) or fixed.get("energy"),
            "uptime": options.get(CONF_UPTIME_ENTITY),
            "system_temp": system["entity_id"] if system else None,
            "cpu_temp": cpu["entity_id"] if cpu else None,
        },
        **lists,
        "events": [_event(event) for event in events],
        "settings_url": f"/config/integrations/integration/{DOMAIN}#config_entry={entry.entry_id}",
    }


def _event(event: dict[str, Any]) -> dict[str, Any]:
    """An event log entry for the events tables."""
    return {
        "time": event.get("timestamp"),
        "sensor": event.get("sensor"),
        "sensor_type": event.get("sensor_type"),
        "event": event.get("event"),
        "severity": event.get("severity"),
        "deasserted": bool(event.get("deasserted")),
    }


def _natural(text: str) -> list[Any]:
    """Sort key that puts FAN2 before FAN10."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


@callback
def truenas_model(hass: HomeAssistant, entry: Any) -> dict[str, Any] | None:
    """TrueNAS Apps' apps (one device each) and its TrueNAS device, by the unique IDs it gives its entities."""
    devices = dr.async_get(hass)
    prefix = f"{entry.entry_id}_"
    apps: dict[str, dict[str, Any]] = {}
    system: dict[str, Any] = {"pools": [], "interfaces": []}
    for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if not _shown(item) or not item.unique_id.startswith(prefix):
            continue
        key = item.unique_id.removeprefix(prefix)
        device = devices.async_get(item.device_id) if item.device_id else None
        app_id = next((i[1] for i in device.identifiers if i[0] == TRUENAS), None) if device else None
        if device and app_id and app_id != entry.entry_id:  # an app's device: <entry id>_<app>
            app = app_id.removeprefix(prefix)
            kind = key.removeprefix(f"{app}_")
            if kind in APP_KINDS:
                apps.setdefault(
                    app,
                    {
                        "name": device.name_by_user or device.name or app,
                        "device_id": device.id,
                        "category": app_category(app),
                    },
                )
                apps[app][kind] = item.entity_id
        elif key.startswith("pool_"):
            system["pools"].append({"entity_id": item.entity_id, "name": key.removeprefix("pool_")})
        elif key.startswith("interface_") and key.endswith(("_rx", "_tx")):
            system["interfaces"].append({"entity_id": item.entity_id, "name": key.removeprefix("interface_")})
        elif key in SYSTEM_KINDS:
            system[key] = item.entity_id
    if not apps and len(system) == 2 and not system["pools"]:
        return None
    used = {app["category"] for app in apps.values()}
    return {
        "entry_id": entry.entry_id,
        "name": entry.title,
        "apps": sorted(apps.values(), key=lambda app: app["name"].lower()),
        "categories": [{"name": name, "icon": ICONS[name]} for name in ORDER if name in used],
        "system": system,
        "has_logs": hass.services.has_service(TRUENAS, "get_logs"),
    }
