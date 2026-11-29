/*
 * IPMI's Homelab dashboard for Home Assistant: the cards, the dashboard strategy that lays them out, and the one-time
 * creation of the "Home Lab" dashboard.
 *
 * Served by Home Assistant itself (custom_components/ipmi/frontend/, see dashboard.py) and loaded on every page of its
 * frontend. Plain JavaScript with no libraries: nothing is loaded from other sites and nothing is sent anywhere but
 * Home Assistant. Colours come from the Home Assistant theme, so the cards follow light and dark mode.
 *
 *   custom:ipmi-homelab        dashboard strategy: Overview, one tab per server, Applications (with TrueNAS Apps)
 *   custom:ipmi-overview-card  every server at a glance
 *   custom:ipmi-server-card    one server in detail                       { entry_id }
 *   custom:ipmi-apps-card      TrueNAS Apps' applications                 { entry_id } (optional: the first)
 *
 * What to show comes from the ipmi/dashboard websocket command (admins only), which sorts each server's entities by
 * what they are; the values come from the entities' states as usual.
 */

const DASHBOARD_URL = "home-lab";
const ASSETS = "/ipmi_dashboard";
const MODEL_TTL = 15000; // ms: how long a fetched model is used before asking again
const HISTORY_TTL = 600000; // ms: trends and "today" are fetched again after 10 minutes

// ------------------------------------------------------------------------------------------------------------------
// Small helpers
// ------------------------------------------------------------------------------------------------------------------
const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c]);

const stateOf = (hass, id) => (id ? hass.states[id] : undefined);
const numberOf = (hass, id) => {
  const st = stateOf(hass, id);
  const value = st ? parseFloat(st.state) : NaN;
  return Number.isFinite(value) ? value : null;
};
const isOn = (hass, id) => stateOf(hass, id)?.state === "on";
const unitOf = (hass, id) => stateOf(hass, id)?.attributes?.unit_of_measurement || "";
const usable = (hass, id) => {
  const st = stateOf(hass, id);
  return !!st && st.state !== "unavailable" && st.state !== "unknown";
};

/** An entity's state as Home Assistant shows it (unit, precision, translated words). */
function shown(hass, id, fallback = "—") {
  const st = stateOf(hass, id);
  if (!st || st.state === "unavailable" || st.state === "unknown") return fallback;
  try {
    return hass.formatEntityState ? hass.formatEntityState(st) : `${st.state} ${unitOf(hass, id)}`.trim();
  } catch (error) {
    return st.state;
  }
}

function round(value, digits = 0) {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

function number(hass, value, digits = 0) {
  if (value === null || value === undefined) return "—";
  try {
    return new Intl.NumberFormat(hass.locale?.language || navigator.language, {
      maximumFractionDigits: digits,
      minimumFractionDigits: 0,
    }).format(value);
  } catch (error) {
    return String(round(value, digits));
  }
}

function average(values) {
  const list = values.filter((v) => v !== null && Number.isFinite(v));
  return list.length ? list.reduce((a, b) => a + b, 0) / list.length : null;
}

/** "2d 14h", "3h 12m", "8m" */
function duration(seconds) {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) return "—";
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  return `${m}m`;
}

function bytes(value) {
  if (value === null || !Number.isFinite(value)) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (Math.abs(value) >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${round(value, value >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
}

function rate(bytesPerSecond) {
  if (bytesPerSecond === null || !Number.isFinite(bytesPerSecond)) return "—";
  const bits = bytesPerSecond * 8;
  if (bits >= 1e9) return `${round(bits / 1e9, 1)} Gbps`;
  if (bits >= 1e6) return `${round(bits / 1e6, 1)} Mbps`;
  if (bits >= 1e3) return `${round(bits / 1e3, 0)} Kbps`;
  return `${round(bits, 0)} bps`;
}

/** A value in base units from a state with a data-size or data-rate unit (TrueNAS Apps reports MiB, KiB/s...). */
const SCALE = {
  B: 1, kB: 1e3, KB: 1e3, KiB: 1024, MB: 1e6, MiB: 1024 ** 2, GB: 1e9, GiB: 1024 ** 3, TB: 1e12, TiB: 1024 ** 4,
  "B/s": 1, "kB/s": 1e3, "KB/s": 1e3, "KiB/s": 1024, "MB/s": 1e6, "MiB/s": 1024 ** 2, "GB/s": 1e9, "GiB/s": 1024 ** 3,
  "bit/s": 1 / 8, "kbit/s": 1e3 / 8, "Mbit/s": 1e6 / 8, "Gbit/s": 1e9 / 8,
};
function inBase(hass, id) {
  const value = numberOf(hass, id);
  if (value === null) return null;
  return value * (SCALE[unitOf(hass, id)] ?? 1);
}

function dateTime(hass, value, withDate = true) {
  if (!value) return "—";
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const language = hass.locale?.language || navigator.language;
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  const time = date.toLocaleTimeString(language, { hour: "2-digit", minute: "2-digit" });
  if (!withDate || sameDay) return time;
  return `${date.toLocaleDateString(language, { month: "short", day: "numeric" })}, ${time}`;
}

function moreInfo(element, entityId) {
  if (!entityId) return;
  element.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
}

function navigate(path) {
  history.pushState(null, "", path);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
}

function openLink(url) {
  if (url) window.open(url, "_blank", "noopener,noreferrer");
}

const APPS_SHOWN = 12; // apps on the Applications tab before the list scrolls

// The Cards/List choices are remembered in this browser (only there: nothing is sent anywhere)
const REMEMBERED = ["view", "appView"];
const STORAGE_KEY = "ipmi-dashboard-views";

function remembered() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
    return Object.fromEntries(REMEMBERED.filter((key) => typeof saved[key] === "string").map((key) => [key, saved[key]]));
  } catch (error) {
    return {};
  }
}

function remember(change) {
  if (!REMEMBERED.some((key) => key in change)) return;
  try {
    const saved = { ...remembered(), ...Object.fromEntries(REMEMBERED.filter((key) => key in change).map((key) => [key, change[key]])) };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
  } catch (error) {
    // private windows and blocked storage: the choice just isn't remembered
  }
}

function slug(text) {
  return String(text || "server").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "server";
}

// ------------------------------------------------------------------------------------------------------------------
// Data from Home Assistant: the model, history and statistics (all through Home Assistant's own websocket)
// ------------------------------------------------------------------------------------------------------------------
const cache = { model: null, at: 0, pending: null, history: new Map() };

async function fetchModel(hass, force = false) {
  if (!force && cache.model && Date.now() - cache.at < MODEL_TTL) return cache.model;
  if (!cache.pending) {
    cache.pending = hass
      .callWS({ type: "ipmi/dashboard" })
      .then((model) => {
        cache.model = model;
        cache.at = Date.now();
        return model;
      })
      .finally(() => {
        cache.pending = null;
      });
  }
  return cache.pending;
}

/** Each entity's value `hoursAgo` hours ago, from the recorder (null where there's none). */
async function valuesAgo(hass, entityIds, hoursAgo) {
  const ids = entityIds.filter(Boolean);
  if (!ids.length) return {};
  const key = `ago:${hoursAgo}:${ids.join(",")}`;
  const hit = cache.history.get(key);
  if (hit && Date.now() - hit.at < HISTORY_TTL) return hit.value;
  const end = new Date(Date.now() - hoursAgo * 3600000);
  const start = new Date(end.getTime() - 3600000);
  let value = {};
  try {
    const result = await hass.callWS({
      type: "history/history_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      entity_ids: ids,
      minimal_response: true,
      no_attributes: true,
      include_start_time_state: true,
    });
    for (const id of ids) {
      const states = result[id] || [];
      const last = states.length ? parseFloat(states[states.length - 1].s) : NaN;
      value[id] = Number.isFinite(last) ? last : null;
    }
  } catch (error) {
    value = {};
  }
  cache.history.set(key, { at: Date.now(), value });
  return value;
}

/** How much a total (kWh) sensor went up today, from the long-term statistics. */
async function changeToday(hass, entityId) {
  if (!entityId) return null;
  const key = `today:${entityId}`;
  const hit = cache.history.get(key);
  if (hit && Date.now() - hit.at < HISTORY_TTL) return hit.value;
  let value = null;
  try {
    const result = await hass.callWS({
      type: "recorder/statistic_during_period",
      statistic_id: entityId,
      calendar: { period: "day" },
      types: ["change"],
    });
    value = Number.isFinite(result?.change) ? result.change : null;
  } catch (error) {
    value = null;
  }
  cache.history.set(key, { at: Date.now(), value });
  return value;
}

async function logbook(hass, entityIds, hours) {
  const ids = entityIds.filter(Boolean);
  if (!ids.length) return [];
  const key = `logbook:${hours}:${ids.join(",")}`;
  const hit = cache.history.get(key);
  if (hit && Date.now() - hit.at < 60000) return hit.value;
  let value = [];
  try {
    value = await hass.callWS({
      type: "logbook/get_events",
      start_time: new Date(Date.now() - hours * 3600000).toISOString(),
      entity_ids: ids,
    });
  } catch (error) {
    value = [];
  }
  cache.history.set(key, { at: Date.now(), value });
  return value;
}

// ------------------------------------------------------------------------------------------------------------------
// What the cards work out from a server's entities
// ------------------------------------------------------------------------------------------------------------------
function serverStatus(hass, server) {
  const power = server.entities.power;
  if (!usable(hass, power)) return { key: "unreachable", label: "Not answering", tone: "error" };
  if (isOn(hass, power)) return { key: "on", label: "Online", tone: "success" };
  return { key: "off", label: "Off", tone: "muted" };
}

function fanAverage(hass, server) {
  return average(server.fans.map((f) => numberOf(hass, f.entity_id)).filter((v) => v !== null && v > 0));
}

/** Uptime in seconds: the uptime entity (a boot time, or a duration), or how long it's been powered on. */
function uptimeSeconds(hass, server) {
  const id = server.entities.uptime;
  const st = stateOf(hass, id);
  if (st && usable(hass, id)) {
    if (st.attributes.device_class === "timestamp") {
      const since = new Date(st.state);
      if (!Number.isNaN(since.getTime())) return (Date.now() - since.getTime()) / 1000;
    }
    const value = parseFloat(st.state);
    const factor = { s: 1, min: 60, h: 3600, d: 86400, ms: 0.001 }[st.attributes.unit_of_measurement] ?? 1;
    if (Number.isFinite(value)) return value * factor;
  }
  // IPMI can't read the operating system's uptime, and the power state's last change resets when Home Assistant
  // restarts, so without an uptime entity (Configure > Dashboard) there's nothing honest to show.
  return null;
}

/** "normal", "warning" or "critical" for a numeric sensor, from the BMC's health and its thresholds. */
function sensorStatus(hass, sensor) {
  const st = stateOf(hass, sensor.entity_id);
  if (!st || !usable(hass, sensor.entity_id)) return { label: "No reading", tone: "muted" };
  const health = st.attributes.health;
  const value = parseFloat(st.state);
  if (health === "critical" || health === "failed") return { label: "Critical", tone: "error" };
  if (Number.isFinite(value)) {
    if (sensor.upper_critical !== undefined && value >= sensor.upper_critical) return { label: "Critical", tone: "error" };
    if (sensor.lower_critical !== undefined && value <= sensor.lower_critical) return { label: "Critical", tone: "error" };
    if (sensor.upper_non_critical !== undefined && value >= sensor.upper_non_critical) return { label: "Warning", tone: "warning" };
    if (sensor.lower_non_critical !== undefined && value <= sensor.lower_non_critical) return { label: "Warning", tone: "warning" };
  }
  if (health === "warning") return { label: "Warning", tone: "warning" };
  return { label: "Normal", tone: "success" };
}

function discreteStatus(hass, entityId) {
  if (!usable(hass, entityId)) return { label: "No reading", tone: "muted" };
  // A lock-class sensor (the front panel buttons) is "on" when unlocked, which is the normal state
  if (stateOf(hass, entityId)?.attributes.device_class === "lock") {
    return isOn(hass, entityId) ? { label: "Usable", tone: "success" } : { label: "Locked", tone: "warning" };
  }
  return isOn(hass, entityId) ? { label: "Problem", tone: "error" } : { label: "OK", tone: "success" };
}

function findSensor(server, entityId) {
  return [...server.temperatures, ...server.fans, ...server.voltages, ...server.power_readings].find(
    (s) => s.entity_id === entityId
  );
}

const POWER_ACTIONS = [
  { key: "power_on", label: "Power on", icon: "mdi:power", tone: "success" },
  { key: "shutdown", label: "Shut down", icon: "mdi:power-settings", confirm: "ask the operating system to shut down" },
  { key: "power_off", label: "Power off (force)", icon: "mdi:power", tone: "error", confirm: "cut the power at once; unsaved work is lost" },
  { key: "reset", label: "Reset", icon: "mdi:restart", confirm: "reset it at once, like the reset button" },
  { key: "power_cycle", label: "Power cycle", icon: "mdi:sync", tone: "info", confirm: "turn it off and on again at once" },
];

function eventTone(event) {
  const text = `${event.event || ""} ${event.sensor_type || ""}`.toLowerCase();
  if (event.deasserted) return { icon: "mdi:information-outline", tone: "info", kind: "Cleared" };
  if (/critical|fail|lost|error|non-recoverable|thermtrip/.test(text)) return { icon: "mdi:alert-circle", tone: "error", kind: "Critical" };
  if (/warning|non-critical|prochot|threshold/.test(text)) return { icon: "mdi:alert", tone: "warning", kind: "Warning" };
  if (/power|ac |restor/.test(text)) return { icon: "mdi:power", tone: "success", kind: "Power" };
  return { icon: "mdi:information-outline", tone: "info", kind: "Sensor" };
}

// ------------------------------------------------------------------------------------------------------------------
// Shared look: Home Assistant's theme variables, so light and dark mode follow the user's settings
// ------------------------------------------------------------------------------------------------------------------
const STYLE = `
  :host { display: block; --ipmi-gap: 16px; --ipmi-radius: var(--ha-card-border-radius, 12px);
    --ipmi-text: var(--primary-text-color); --ipmi-muted: var(--secondary-text-color);
    --ipmi-line: var(--divider-color, rgba(127,127,127,.2)); --ipmi-accent: var(--primary-color);
    --ipmi-success: var(--success-color, #43a047); --ipmi-error: var(--error-color, #db4437);
    --ipmi-warning: var(--warning-color, #ffa600); --ipmi-info: var(--info-color, #039be5);
    --ipmi-surface: var(--secondary-background-color, rgba(127,127,127,.08)); color: var(--ipmi-text); }
  * { box-sizing: border-box; }
  .page { display: flex; flex-direction: column; gap: var(--ipmi-gap); padding: 8px; max-width: 1700px; margin: 0 auto; }
  ha-card { padding: 16px; overflow: hidden; }
  h2 { font-size: 1.15rem; font-weight: 600; margin: 0; }
  h3 { font-size: 1rem; font-weight: 600; margin: 0; }
  .muted { color: var(--ipmi-muted); }
  .small { font-size: .85rem; }
  .row { display: flex; align-items: center; gap: 12px; }
  .between { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  .grow { flex: 1; min-width: 0; }
  .success { color: var(--ipmi-success); } .error { color: var(--ipmi-error); } .warning { color: var(--ipmi-warning); }
  .info { color: var(--ipmi-info); } .accent { color: var(--ipmi-accent); }
  .dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; background: currentColor; flex: none; }
  .header { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
  .header .title { font-size: 1.6rem; font-weight: 600; line-height: 1.2; }
  .clock { text-align: right; } .clock .time { font-size: 1.3rem; font-weight: 600; }
  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: var(--ipmi-gap); }
  .tile { display: flex; gap: 14px; align-items: center; padding: 16px; }
  .tile ha-icon { --mdc-icon-size: 40px; flex: none; }
  .tile .value { font-size: 1.6rem; font-weight: 600; line-height: 1.2; }
  .tile .label { color: var(--ipmi-text); }
  .tile .sub { font-size: .85rem; color: var(--ipmi-muted); margin-top: 2px; }
  .tile > div { min-width: 0; }
  .tiles.compact .tile { gap: 10px; padding: 14px 12px; }
  .tiles.compact .tile ha-icon { --mdc-icon-size: 32px; }
  .tiles.compact .value { font-size: 1.35rem; }
  .tiles.compact .label, .tiles.compact .sub { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .bar { height: 6px; border-radius: 3px; background: var(--ipmi-surface); overflow: hidden; margin-top: 8px; }
  .bar > span { display: block; height: 100%; border-radius: 3px; background: currentColor; }
  button { font: inherit; color: inherit; cursor: pointer; }
  .btn { display: inline-flex; align-items: center; justify-content: center; gap: 6px; padding: 7px 12px;
    border-radius: 8px; border: 1px solid var(--ipmi-line); background: transparent; color: var(--ipmi-text);
    font-size: .9rem; white-space: nowrap; }
  .btn:hover { background: var(--ipmi-surface); }
  .btn.primary { background: var(--ipmi-accent); border-color: var(--ipmi-accent); color: var(--text-primary-color, #fff); }
  .btn.small { padding: 4px 8px; font-size: .8rem; }
  .btn ha-icon { --mdc-icon-size: 18px; }
  .btn[disabled] { opacity: .45; cursor: default; }
  .seg { display: inline-flex; border: 1px solid var(--ipmi-line); border-radius: 8px; overflow: hidden; }
  .seg button { border: 0; background: transparent; padding: 6px 12px; display: inline-flex; gap: 6px; align-items: center; }
  .seg button.on { background: var(--ipmi-accent); color: var(--text-primary-color, #fff); }
  .seg ha-icon { --mdc-icon-size: 18px; }
  .action { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; padding: 14px 10px;
    border-radius: 10px; border: 1px solid var(--ipmi-line); background: var(--ipmi-surface); min-width: 110px; flex: 1; }
  .action ha-icon { --mdc-icon-size: 30px; }
  .action.success { border-color: color-mix(in srgb, var(--ipmi-success) 45%, transparent); background: color-mix(in srgb, var(--ipmi-success) 10%, transparent); }
  .action.error { border-color: color-mix(in srgb, var(--ipmi-error) 45%, transparent); background: color-mix(in srgb, var(--ipmi-error) 10%, transparent); }
  .action.info { border-color: color-mix(in srgb, var(--ipmi-info) 45%, transparent); background: color-mix(in srgb, var(--ipmi-info) 10%, transparent); }
  .action span { color: var(--ipmi-text); font-weight: 500; text-align: center; }
  .action .sub { font-size: .78rem; color: var(--ipmi-muted); font-weight: 400; }
  .actions { display: flex; gap: 10px; flex-wrap: wrap; }
  table { width: 100%; border-collapse: collapse; font-size: .9rem; }
  th { text-align: left; font-weight: 500; color: var(--ipmi-muted); padding: 8px 10px; background: var(--ipmi-surface); }
  td { padding: 8px 10px; border-top: 1px solid var(--ipmi-line); }
  tr.click { cursor: pointer; } tr.click:hover td { background: var(--ipmi-surface); }
  .status { display: inline-flex; gap: 6px; align-items: center; }
  .status ha-icon { --mdc-icon-size: 16px; }
  .chip { display: inline-flex; gap: 6px; align-items: center; border: 1px solid var(--ipmi-line); border-radius: 8px; padding: 4px 10px; font-size: .85rem; }
  .chips { display: flex; gap: 8px; flex-wrap: wrap; }
  .tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--ipmi-line); flex-wrap: wrap; }
  .tabs button { border: 0; background: none; padding: 10px 14px; color: var(--ipmi-muted); border-bottom: 2px solid transparent; }
  .tabs button.on { color: var(--ipmi-accent); border-bottom-color: var(--ipmi-accent); }
  .menu { position: relative; display: inline-block; }
  .menu .items { position: absolute; z-index: 5; top: calc(100% + 4px); left: 0; min-width: 190px; padding: 6px;
    background: var(--card-background-color, var(--ha-card-background, #fff)); border: 1px solid var(--ipmi-line);
    border-radius: 10px; box-shadow: var(--ha-card-box-shadow, 0 4px 18px rgba(0,0,0,.25)); }
  .menu .items.right { left: auto; right: 0; }
  .menu .items button { display: flex; width: 100%; gap: 10px; align-items: center; border: 0; background: none; padding: 8px 10px; border-radius: 6px; text-align: left; }
  .menu .items button:hover { background: var(--ipmi-surface); }
  .menu .items ha-icon { --mdc-icon-size: 18px; }
  .grid { display: grid; gap: var(--ipmi-gap); }
  .empty { padding: 24px; text-align: center; color: var(--ipmi-muted); }
  .kv { display: grid; grid-template-columns: auto 1fr; gap: 8px 16px; font-size: .9rem; align-items: center; }
  .kv .k { color: var(--ipmi-muted); display: flex; gap: 8px; align-items: center; }
  .kv ha-icon { --mdc-icon-size: 18px; }
  .link { color: var(--ipmi-accent); background: none; border: 0; padding: 0; font-size: .9rem; }
  .tip { display: flex; gap: 12px; padding: 12px 14px; border-radius: 10px; background: var(--ipmi-surface); border: 1px solid var(--ipmi-line); }
  .overlay { position: fixed; inset: 0; z-index: 10; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; padding: 16px; }
  .dialog { background: var(--card-background-color, var(--ha-card-background, #fff)); color: var(--ipmi-text);
    border-radius: 14px; padding: 20px; width: min(520px, 100%); box-shadow: 0 10px 40px rgba(0,0,0,.35); }
  .dialog.wide { width: min(980px, 100%); max-height: 85vh; display: flex; flex-direction: column; }
  .dialog pre { flex: 1; overflow: auto; background: var(--ipmi-surface); padding: 12px; border-radius: 8px; font-size: .8rem; white-space: pre-wrap; word-break: break-all; margin: 12px 0; }
  .dialog .actions { justify-content: flex-end; margin-top: 16px; }
  select, input[type=search] { font: inherit; color: var(--ipmi-text); background: var(--ipmi-surface); border: 1px solid var(--ipmi-line); border-radius: 8px; padding: 7px 10px; }
  .chart { min-height: 220px; }
  .chart-card ha-card { box-shadow: none; }
  @media (max-width: 700px) { .page { padding: 0; } .header .title { font-size: 1.3rem; } .tile .value { font-size: 1.3rem; } }
`;

// ------------------------------------------------------------------------------------------------------------------
// Base card: renders when what it shows changes, keeps embedded chart cards alive, handles clicks and confirmation
// ------------------------------------------------------------------------------------------------------------------
// ------------------------------------------------------------------------------------------------------------------
// Updating in place: a redraw changes only what differs, so icons, pictures, charts, menus and scroll positions stay
// put and nothing flickers. Children with a data-key are matched by it (the app list reorders as figures change).
// ------------------------------------------------------------------------------------------------------------------
const keyOf = (node) => (node.nodeType === Node.ELEMENT_NODE ? node.getAttribute("data-key") : null);

function sameKind(a, b) {
  return a.nodeType === b.nodeType && a.nodeName === b.nodeName && keyOf(a) === keyOf(b)
    && (a.nodeType !== Node.ELEMENT_NODE || a.getAttribute("data-chart") === b.getAttribute("data-chart"));
}

function morphAttributes(from, to) {
  for (const { name } of [...from.attributes]) if (!to.hasAttribute(name)) from.removeAttribute(name);
  for (const { name, value } of [...to.attributes]) if (from.getAttribute(name) !== value) from.setAttribute(name, value);
  // A form field's shown value is a property, not the attribute; leave the one being typed in alone
  if ((from.nodeName === "INPUT" || from.nodeName === "TEXTAREA") && from !== from.getRootNode().activeElement) {
    const value = to.getAttribute("value") ?? "";
    if (from.value !== value) from.value = value;
  }
}

function morphNode(from, to) {
  if (from.nodeType !== Node.ELEMENT_NODE) {
    if (from.nodeValue !== to.nodeValue) from.nodeValue = to.nodeValue;
    return;
  }
  morphAttributes(from, to);
  if (from.hasAttribute("data-chart")) return; // Home Assistant's own card lives in here, and keeps itself up to date
  morphChildren(from, to);
  if (from.nodeName === "SELECT") {
    const chosen = [...to.options].find((o) => o.hasAttribute("selected"));
    if (chosen && from.value !== chosen.value) from.value = chosen.value;
  }
}

/** Make `from`'s children look like `to`'s, reusing the nodes that are already there. `keep` children are left. */
function morphChildren(from, to, keep = () => false) {
  const keyed = new Map();
  for (const child of from.childNodes) if (keyOf(child) !== null) keyed.set(keyOf(child), child);
  let at = from.firstChild;
  const skip = () => {
    while (at && keep(at)) at = at.nextSibling;
  };
  for (const want of [...to.childNodes]) {
    skip();
    const key = keyOf(want);
    let have = key !== null ? keyed.get(key) : at;
    if (have && (have === at || key !== null) && sameKind(have, want)) {
      if (key !== null) keyed.delete(key);
      if (have !== at) from.insertBefore(have, at);
      else at = at.nextSibling;
      morphNode(have, want);
    } else {
      from.insertBefore(want, at); // nothing to reuse here: take the new node as it is
    }
  }
  skip();
  while (at) {
    const next = at.nextSibling;
    if (!keep(at)) at.remove();
    at = next;
  }
}

class IpmiCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.ui = remembered();
    this.model = null;
    this.extra = {};
    this.charts = new Map();
    this.signature = "";
    this.shadowRoot.addEventListener("click", (event) => this.onClick(event));
    this.shadowRoot.addEventListener("change", (event) => this.onChange(event));
    this.shadowRoot.addEventListener("input", (event) => this.onInput(event));
  }

  setConfig(config) {
    this.config = config || {};
  }

  getCardSize() {
    return 20;
  }

  getGridOptions() {
    return { columns: "full" };
  }

  set hass(hass) {
    this._hass = hass;
    for (const chart of this.charts.values()) chart.element.hass = hass;
    this.refresh();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this.timer = setInterval(() => this.refresh(true), 30000); // clocks, "uptime", and a fresh model now and then
    this.refresh(true);
  }

  disconnectedCallback() {
    clearInterval(this.timer);
    this.resizer?.disconnect();
    this.resizer = null;
  }

  async refresh(force = false) {
    if (!this._hass) return;
    try {
      this.model = await fetchModel(this._hass, force && Date.now() - cache.at > MODEL_TTL);
      this.error = null;
    } catch (error) {
      this.error = error?.message || String(error);
    }
    this.schedule(force);
  }

  schedule(force = false) {
    if (this.pending) return;
    this.pending = true;
    requestAnimationFrame(() => {
      this.pending = false;
      this.draw(force);
    });
  }

  /** The entities this card shows; it redraws only when one of them (or its own state) changes. */
  watched() {
    return [];
  }

  draw(force) {
    const hass = this._hass;
    if (!hass) return;
    const states = this.watched()
      .filter(Boolean)
      .map((id) => {
        const st = hass.states[id];
        return st ? `${id}=${st.state}@${st.last_changed}` : `${id}=-`;
      });
    const signature = JSON.stringify([states, this.ui, this.extra, cache.at, this.error, hass.themes?.darkMode]);
    if (!force && signature === this.signature) return;
    this.signature = signature;
    const focused = this.shadowRoot.activeElement;
    const focus = focused?.dataset?.focus ? { key: focused.dataset.focus, at: focused.selectionStart } : null;
    // Scrolled boxes (the app list) keep their place when the card redraws
    const scrolled = Object.fromEntries([...this.shadowRoot.querySelectorAll("[data-scroll]")].map((el) => [el.dataset.scroll, el.scrollTop]));
    const next = document.createElement("template");
    next.innerHTML = `<style>${STYLE}${this.css ? this.css() : ""}</style>${this.body()}`;
    morphChildren(this.shadowRoot, next.content, (node) => node === this.dialog);
    this.placeCharts();
    this.afterRender?.();
    for (const el of this.shadowRoot.querySelectorAll("[data-scroll]")) el.scrollTop = scrolled[el.dataset.scroll] || 0;
    if (focus) {
      const again = this.shadowRoot.querySelector(`[data-focus="${focus.key}"]`);
      if (again) {
        again.focus();
        if (again.setSelectionRange && focus.at !== null) again.setSelectionRange(focus.at, focus.at);
      }
    }
  }

  body() {
    if (this.error) return `<ha-card><div class="empty">Couldn't load the Homelab dashboard: ${esc(this.error)}</div></ha-card>`;
    if (!this.model) return `<ha-card><div class="empty">Loading…</div></ha-card>`;
    return this.render(this._hass, this.model);
  }

  /** A slot for one of Home Assistant's own cards (charts, entity rows), kept between redraws. */
  slot(key, config) {
    const want = JSON.stringify(config);
    const existing = this.charts.get(key);
    if (!existing || existing.config !== want) {
      this.charts.set(key, { config: want, element: null, wanted: config });
      this.makeChart(key, config);
    }
    return `<div class="chart-card" data-chart="${esc(key)}"></div>`;
  }

  async makeChart(key, config) {
    const helpers = await window.loadCardHelpers();
    const entry = this.charts.get(key);
    if (!entry || entry.config !== JSON.stringify(config)) return;
    const element = helpers.createCardElement(config);
    element.hass = this._hass;
    entry.element = element;
    this.placeCharts();
  }

  placeCharts() {
    for (const holder of this.shadowRoot.querySelectorAll("[data-chart]")) {
      const entry = this.charts.get(holder.dataset.chart);
      if (entry?.element && entry.element.parentNode !== holder) holder.appendChild(entry.element);
    }
  }

  onClick(event) {
    const target = event.target.closest("[data-action]");
    if (!target) {
      if (this.ui.menu) {
        this.ui = { ...this.ui, menu: null };
        this.schedule();
      }
      return;
    }
    const { action, value, entity, url, path } = target.dataset;
    if (action === "more-info") moreInfo(this, entity);
    else if (action === "open") openLink(url);
    else if (action === "go") navigate(path);
    else if (action === "menu") this.setUi({ menu: this.ui.menu === value ? null : value });
    else if (action === "ui") this.setUi(JSON.parse(value));
    else if (action === "press") this.confirmThen(target.dataset.confirm, target.dataset.title, () => this.callService("button", "press", entity));
    else if (action === "toggle") this.confirmThen(target.dataset.confirm, target.dataset.title, () => this.callService("homeassistant", "toggle", entity));
    else if (action === "service") {
      const [domain, service] = value.split(".");
      this.confirmThen(target.dataset.confirm, target.dataset.title, () => this.callService(domain, service, entity));
    } else if (action === "confirm-yes") {
      const run = this.confirmRun;
      this.closeDialog();
      if (run) run();
    } else if (action === "close") this.closeDialog();
    else this.onAction?.(action, target.dataset, event);
  }

  onChange(event) {
    const target = event.target;
    if (target.dataset?.ui) this.setUi({ [target.dataset.ui]: target.value });
  }

  onInput(event) {
    const target = event.target;
    if (target.dataset?.uiInput) this.setUi({ [target.dataset.uiInput]: target.value });
  }

  setUi(change) {
    this.ui = { ...this.ui, menu: null, ...change };
    remember(change);
    this.schedule();
  }

  async callService(domain, service, entityId) {
    try {
      await this._hass.callService(domain, service, entityId ? { entity_id: entityId } : {});
    } catch (error) {
      this.showDialog("That didn't work", esc(error?.message || error));
    }
  }

  confirmThen(question, title, run) {
    if (!question) {
      run();
      return;
    }
    this.confirmRun = run;
    this.showDialog(title || "Are you sure?", esc(question), true);
  }

  showDialog(title, html, ask = false, wide = false, actions = null) {
    this.closeDialog();
    const overlay = document.createElement("div");
    overlay.className = "overlay";
    overlay.innerHTML = `<div class="dialog ${wide ? "wide" : ""}" role="dialog" aria-modal="true">
      <h2>${esc(title)}</h2><div class="muted" style="margin-top:8px">${html}</div>
      <div class="actions">${actions ?? (ask ? `<button class="btn" data-action="close">Cancel</button>
        <button class="btn primary" data-action="confirm-yes">Yes, do it</button>` : `<button class="btn primary" data-action="close">Close</button>`)}</div></div>`;
    overlay.addEventListener("click", (event) => {
      if (event.target === overlay) this.closeDialog();
    });
    this.shadowRoot.appendChild(overlay);
    this.dialog = overlay;
  }

  closeDialog() {
    this.dialog?.remove();
    this.dialog = null;
  }

  // --- pieces shared by the cards ---
  tile(icon, tone, value, label, sub, bar) {
    return `<ha-card class="tile"><ha-icon class="${tone}" icon="${icon}"></ha-icon><div class="grow">
      <div class="value">${value}</div><div class="label">${label}</div>${sub ? `<div class="sub">${sub}</div>` : ""}
      ${bar ? `<div class="bar ${bar.tone}"><span style="width:${Math.max(0, Math.min(100, bar.percent))}%"></span></div>` : ""}
    </div></ha-card>`;
  }

  powerMenu(server, key, compact = false) {
    const items = POWER_ACTIONS.filter((a) => server.entities[a.key]);
    if (!items.length) return "";
    const open = this.ui.menu === key;
    return `<div class="menu"><button class="btn ${compact ? "small" : ""}" data-action="menu" data-value="${esc(key)}">
      <ha-icon icon="mdi:power"></ha-icon>Power<ha-icon icon="mdi:chevron-down"></ha-icon></button>
      ${open ? `<div class="items">${items.map((a) => this.pressButton(server, a, "menu")).join("")}</div>` : ""}</div>`;
  }

  pressButton(server, action, style) {
    const entity = server.entities[action.key];
    if (!entity) return "";
    const confirm = action.confirm ? `This will ${action.confirm} on ${server.name}.` : "";
    const attrs = `data-action="press" data-entity="${esc(entity)}" data-confirm="${esc(confirm)}" data-title="${esc(`${action.label}: ${server.name}?`)}"`;
    if (style === "menu") return `<button ${attrs}><ha-icon class="${action.tone || ""}" icon="${action.icon}"></ha-icon>${esc(action.label)}</button>`;
    return `<button class="action ${action.tone || ""}" ${attrs}><ha-icon class="${action.tone || "accent"}" icon="${action.icon}"></ha-icon><span>${esc(action.label)}</span></button>`;
  }

  statusCell(status) {
    const icon = { success: "mdi:check-circle", warning: "mdi:alert", error: "mdi:alert-circle", muted: "mdi:minus-circle-outline" }[status.tone];
    return `<span class="status ${status.tone}"><ha-icon icon="${icon}"></ha-icon><span>${esc(status.label)}</span></span>`;
  }

  sensorTable(hass, sensors, nameLabel, valueLabel = "Value") {
    if (!sensors.length) return `<div class="empty small">Nothing to show</div>`;
    return `<table><thead><tr><th>${nameLabel}</th><th>${valueLabel}</th><th>Status</th></tr></thead><tbody>
      ${sensors.map((s) => `<tr class="click" data-action="more-info" data-entity="${esc(s.entity_id)}">
        <td>${esc(s.name)}</td><td>${esc(shown(hass, s.entity_id))}</td><td>${this.statusCell(sensorStatus(hass, s))}</td></tr>`).join("")}
    </tbody></table>`;
  }
}

// ------------------------------------------------------------------------------------------------------------------
// Overview: every server at a glance
// ------------------------------------------------------------------------------------------------------------------
class IpmiOverviewCard extends IpmiCard {
  watched() {
    const servers = this.model?.servers || [];
    return servers.flatMap((s) => [
      s.entities.power, s.entities.system_temp, s.entities.power_draw, s.entities.uptime, s.entities.health,
      ...s.fans.map((f) => f.entity_id),
    ]);
  }

  async refresh(force = false) {
    await super.refresh(force);
    const servers = this.model?.servers || [];
    if (!servers.length || !this._hass) return;
    const temps = servers.map((s) => s.entities.system_temp);
    const power = servers.map((s) => s.entities.power_draw);
    const [hourAgo, dayAgo] = await Promise.all([valuesAgo(this._hass, temps, 1), valuesAgo(this._hass, power, 24)]);
    this.extra = { hourAgo, dayAgo };
    this.schedule();
  }

  render(hass, model) {
    const servers = model.servers;
    const now = new Date();
    const language = hass.locale?.language || navigator.language;
    const header = `<div class="header"><ha-icon icon="mdi:server-network" class="accent" style="--mdc-icon-size:44px"></ha-icon>
      <div class="grow"><div class="title">Home Lab</div><div class="muted">Infrastructure at a glance</div></div>
      <div class="clock"><div class="muted small">${esc(now.toLocaleDateString(language, { weekday: "short", month: "short", day: "numeric", year: "numeric" }))}</div>
      <div class="time">${esc(now.toLocaleTimeString(language, { hour: "2-digit", minute: "2-digit" }))}</div></div>
      <button class="btn" title="IPMI settings" data-action="go" data-path="/config/integrations/integration/ipmi"><ha-icon icon="mdi:cog"></ha-icon></button></div>`;
    if (!servers.length) {
      return `<div class="page">${header}<ha-card><div class="empty">No servers yet. Add one in Settings → Devices &amp; services → Add integration → IPMI.</div></ha-card></div>`;
    }

    const statuses = servers.map((s) => serverStatus(hass, s));
    const reachable = statuses.filter((s) => s.key !== "unreachable").length;
    const online = statuses.filter((s) => s.key === "on").length;
    const temps = servers.map((s) => numberOf(hass, s.entities.system_temp));
    const avgTemp = average(temps);
    const tempUnit = unitOf(hass, servers.find((s) => s.entities.system_temp)?.entities.system_temp) || "°C";
    const oldTemp = average(servers.map((s) => this.extra.hourAgo?.[s.entities.system_temp] ?? null));
    const powers = servers.map((s) => numberOf(hass, s.entities.power_draw)).filter((v) => v !== null);
    const totalPower = powers.length ? powers.reduce((a, b) => a + b, 0) : null;
    const oldPowers = servers.map((s) => this.extra.dayAgo?.[s.entities.power_draw]).filter((v) => v !== null && v !== undefined);
    const oldPower = oldPowers.length ? oldPowers.reduce((a, b) => a + b, 0) : null;
    const fans = average(servers.map((s) => fanAverage(hass, s)));
    const fanProblem = servers.some((s) => s.fans.some((f) => sensorStatus(hass, f).tone === "error"));

    const tempTrend = avgTemp !== null && oldTemp !== null
      ? `<ha-icon icon="${avgTemp >= oldTemp ? "mdi:arrow-up" : "mdi:arrow-down"}" style="--mdc-icon-size:14px"></ha-icon> ${number(hass, Math.abs(avgTemp - oldTemp), 1)}° from last hour`
      : "Over every server";
    const powerTrend = totalPower !== null && oldPower
      ? `<ha-icon icon="${totalPower >= oldPower ? "mdi:arrow-up" : "mdi:arrow-down"}" style="--mdc-icon-size:14px"></ha-icon> ${number(hass, Math.abs((totalPower - oldPower) / oldPower) * 100, 0)}% from yesterday`
      : "Every server added up";
    const tiles = `<div class="tiles">
      ${this.tile("mdi:server", "accent", servers.length, "IPMI Devices", reachable === servers.length ? `<span class="success">All answering</span>` : `<span class="error">${servers.length - reachable} not answering</span>`)}
      ${this.tile(online === servers.length ? "mdi:check-circle" : "mdi:power-standby", online === servers.length ? "success" : "warning", online, "Online", `${servers.length - online} off`)}
      ${this.tile("mdi:thermometer", "error", avgTemp === null ? "—" : `${number(hass, avgTemp, 0)} ${esc(tempUnit)}`, "Avg. System Temp", tempTrend)}
      ${this.tile("mdi:lightning-bolt", "warning", totalPower === null ? "—" : `${number(hass, totalPower, 0)} W`, "Total Power Draw", powerTrend)}
      ${this.tile("mdi:fan", "info", fans === null ? "—" : `${number(hass, fans, 0)} RPM`, "Avg. Fan Speed", fanProblem ? `<span class="error">A fan needs attention</span>` : `<span class="success">Normal range</span>`)}
    </div>`;

    const view = this.ui.view || "cards";
    const devices = `<ha-card><div class="between" style="margin-bottom:14px"><h2>IPMI Devices</h2>
      <div class="row"><span class="muted small">View:</span><div class="seg">
      <button class="${view === "cards" ? "on" : ""}" data-action="ui" data-value='{"view":"cards"}'><ha-icon icon="mdi:view-grid-outline"></ha-icon>Cards</button>
      <button class="${view === "table" ? "on" : ""}" data-action="ui" data-value='{"view":"table"}'><ha-icon icon="mdi:table"></ha-icon>Table</button></div></div></div>
      ${view === "cards" ? this.deviceCards(hass, servers) : this.deviceTable(hass, servers)}</ha-card>`;

    const powerIds = servers.map((s) => s.entities.power_draw).filter(Boolean);
    const tempIds = servers.map((s) => s.entities.system_temp).filter(Boolean);
    const charts = `<div class="grid" style="grid-template-rows:auto auto">
      ${powerIds.length ? this.slot("power", { type: "history-graph", title: "Total Power Draw", hours_to_show: 6, entities: servers.filter((s) => s.entities.power_draw).map((s) => ({ entity: s.entities.power_draw, name: s.name })) }) : ""}
      ${tempIds.length ? this.slot("temps", { type: "history-graph", title: "System Temperatures", hours_to_show: 6, entities: servers.filter((s) => s.entities.system_temp).map((s) => ({ entity: s.entities.system_temp, name: s.name })) }) : ""}
    </div>`;

    return `<div class="page">${header}${tiles}
      <div class="grid ov-top"><div style="min-width:0">${devices}</div>${charts}</div>
      <div class="grid ov-bottom">${this.events(hass, servers)}${this.quickActions(hass, servers)}</div></div>`;
  }

  css() {
    return `.ov-top { grid-template-columns: minmax(0, 2.6fr) minmax(300px, 1fr); align-items: start; }
      .ov-bottom { grid-template-columns: minmax(0, 1.4fr) minmax(300px, 1fr); align-items: start; }
      .ov-top > *, .ov-bottom > * { min-width: 0; }
      @media (max-width: 1100px) { .ov-top, .ov-bottom { grid-template-columns: minmax(0, 1fr); } }
      .devices { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 14px; }
      .device { border: 1px solid var(--ipmi-line); border-radius: 12px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
      .device .name { font-weight: 600; font-size: 1.05rem; cursor: pointer; }
      .device img { width: 100%; height: 64px; object-fit: contain; margin: 4px 0; }
      .device .facts { display: grid; grid-template-columns: 22px 1fr auto; gap: 8px 8px; align-items: center; font-size: .9rem; }
      .device .facts ha-icon { --mdc-icon-size: 20px; }
      .device .facts .v { font-weight: 600; }
      .device .facts .l { color: var(--ipmi-muted); font-size: .8rem; text-align: right; }
      .device .buttons { display: flex; gap: 8px; margin-top: auto; flex-wrap: wrap; }
      .device .buttons > * { flex: 1; } .device .buttons .btn { width: 100%; }`;
  }

  deviceCards(hass, servers) {
    return `<div class="devices">${servers.map((s) => {
      const status = serverStatus(hass, s);
      const fan = fanAverage(hass, s);
      return `<div class="device">
        <div class="row"><ha-icon icon="mdi:server" class="muted"></ha-icon><div class="grow">
          <div class="name" data-action="go" data-path="${esc(this.viewPath(s))}">${esc(s.name)}</div>
          <div class="small ${status.tone}"><span class="dot"></span> ${esc(status.label)}</div></div></div>
        <div class="muted small">${esc([s.manufacturer, s.model].filter(Boolean).join(" ") || "IPMI server")}</div>
        <img src="${esc(s.picture || `${ASSETS}/server.svg`)}" alt="">
        <div class="facts">
          <ha-icon icon="mdi:thermometer" class="error"></ha-icon><span class="v">${esc(shown(hass, s.entities.system_temp))}</span><span class="l">System Temp</span>
          <ha-icon icon="mdi:fan" class="info"></ha-icon><span class="v">${fan === null ? "—" : `${number(hass, fan, 0)} RPM`}</span><span class="l">Fan Speed</span>
          <ha-icon icon="mdi:lightning-bolt" class="warning"></ha-icon><span class="v">${esc(shown(hass, s.entities.power_draw))}</span><span class="l">Power Draw</span>
          <ha-icon icon="mdi:lan" class="accent"></ha-icon><span class="v">${esc(s.ip_address || "—")}</span><span class="l">IP Address</span>
          <ha-icon icon="mdi:clock-outline" class="muted"></ha-icon><span class="v">${esc(duration(uptimeSeconds(hass, s)))}</span><span class="l">Uptime</span>
        </div>
        <div class="buttons">${this.powerMenu(s, `power-${s.entry_id}`)}
          <button class="btn" data-action="open" data-url="${esc(s.bmc_url || "")}" ${s.bmc_url ? "" : "disabled"}><ha-icon icon="mdi:monitor"></ha-icon>Console</button>
          ${s.web_url ? `<button class="btn" data-action="open" data-url="${esc(s.web_url)}" title="${esc(s.web_url)}"><ha-icon icon="mdi:web"></ha-icon>Web UI</button>` : ""}</div>
      </div>`;
    }).join("")}</div>`;
  }

  deviceTable(hass, servers) {
    return `<div style="overflow-x:auto"><table><thead><tr><th>Server</th><th>Status</th><th>Model</th><th>System Temp</th><th>Fan Speed</th><th>Power Draw</th><th>IP Address</th><th>Uptime</th><th></th></tr></thead><tbody>
      ${servers.map((s) => {
        const status = serverStatus(hass, s);
        const fan = fanAverage(hass, s);
        return `<tr><td><button class="link" data-action="go" data-path="${esc(this.viewPath(s))}">${esc(s.name)}</button></td>
          <td class="${status.tone}"><span class="dot"></span> ${esc(status.label)}</td>
          <td>${esc([s.manufacturer, s.model].filter(Boolean).join(" "))}</td>
          <td>${esc(shown(hass, s.entities.system_temp))}</td><td>${fan === null ? "—" : `${number(hass, fan, 0)} RPM`}</td>
          <td>${esc(shown(hass, s.entities.power_draw))}</td><td>${esc(s.ip_address || "—")}</td><td>${esc(duration(uptimeSeconds(hass, s)))}</td>
          <td><div class="row">${this.powerMenu(s, `tpower-${s.entry_id}`, true)}
            <button class="btn small" data-action="open" data-url="${esc(s.bmc_url || "")}" ${s.bmc_url ? "" : "disabled"}><ha-icon icon="mdi:monitor"></ha-icon></button>
            ${s.web_url ? `<button class="btn small" data-action="open" data-url="${esc(s.web_url)}" title="Web UI: ${esc(s.web_url)}" aria-label="Web UI"><ha-icon icon="mdi:web"></ha-icon></button>` : ""}</div></td></tr>`;
      }).join("")}</tbody></table></div>`;
  }

  viewPath(server) {
    const base = location.pathname.split("/").slice(0, 2).join("/");
    return `${base}/${slug(server.name)}`;
  }

  events(hass, servers) {
    const all = servers
      .flatMap((s) => s.events.map((e) => ({ ...e, server: s.name })))
      .sort((a, b) => String(b.time || "").localeCompare(String(a.time || "")));
    const list = this.ui.allEvents ? all : all.slice(0, 5);
    return `<ha-card><div class="between" style="margin-bottom:10px"><h2>Recent Events</h2>
      ${all.length > 5 ? `<button class="link" data-action="ui" data-value='${JSON.stringify({ allEvents: !this.ui.allEvents })}'>${this.ui.allEvents ? "Show fewer" : "Show all"}</button>` : ""}</div>
      ${list.length ? `<div style="overflow-x:auto"><table><thead><tr><th>Time</th><th>Device</th><th>Event</th><th>Details</th></tr></thead><tbody>
      ${list.map((e) => {
        const tone = eventTone(e);
        return `<tr><td>${esc(dateTime(hass, e.time))}</td><td>${esc(e.server)}</td>
          <td><span class="status ${tone.tone}"><ha-icon icon="${tone.icon}"></ha-icon><span style="color:var(--ipmi-text)">${esc(tone.kind)}</span></span></td>
          <td>${esc([e.sensor, e.event].filter(Boolean).join(": "))}${e.deasserted ? " (cleared)" : ""}</td></tr>`;
      }).join("")}</tbody></table></div>` : `<div class="empty">No events in the BMCs' event logs</div>`}</ha-card>`;
  }

  quickActions(hass, servers) {
    const selected = servers.find((s) => s.entry_id === this.ui.selected) || servers[0];
    const action = (key, label, icon, tone) => {
      const a = POWER_ACTIONS.find((p) => p.key === key);
      const entity = selected.entities[key];
      const confirm = a.confirm ? `This will ${a.confirm} on ${selected.name}.` : "";
      return `<button class="action ${tone}" data-action="press" data-entity="${esc(entity || "")}" data-confirm="${esc(confirm)}"
        data-title="${esc(`${label}: ${selected.name}?`)}" ${entity ? "" : "disabled"}><ha-icon class="${tone}" icon="${icon}"></ha-icon>
        <span>${label}<div class="sub">${esc(selected.name)}</div></span></button>`;
    };
    return `<ha-card><div class="between" style="margin-bottom:12px"><h2>Quick Actions</h2>
      <select data-ui="selected" aria-label="Server">${servers.map((s) => `<option value="${esc(s.entry_id)}" ${s === selected ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select></div>
      <div class="actions">${action("power_on", "Power On", "mdi:power", "success")}${action("power_off", "Power Off", "mdi:power", "error")}
      ${action("power_cycle", "Power Cycle", "mdi:sync", "info")}
      <button class="action" data-action="open" data-url="${esc(selected.bmc_url || "")}" ${selected.bmc_url ? "" : "disabled"}><ha-icon class="muted" icon="mdi:monitor"></ha-icon><span>Open Console<div class="sub">${esc(selected.name)}</div></span></button></div>
      <div class="tip" style="margin-top:14px"><ha-icon class="info" icon="mdi:information"></ha-icon><div><div class="info" style="font-weight:600">Tip</div>
      <div class="small muted">Use the tabs above to see each server in detail and control it. Power Off cuts the power at once; use a server's Shut down to let its operating system finish first.</div></div></div></ha-card>`;
  }
}

// ------------------------------------------------------------------------------------------------------------------
// One server in detail
// ------------------------------------------------------------------------------------------------------------------
class IpmiServerCard extends IpmiCard {
  server() {
    const servers = this.model?.servers || [];
    return servers.find((s) => s.entry_id === this.config.entry_id) || null;
  }

  watched() {
    const s = this.server();
    if (!s) return [];
    return [
      ...Object.values(s.entities),
      ...[s.temperatures, s.fans, s.voltages, s.power_readings, s.status, s.chassis, s.fan_duty].flat().map((x) => x.entity_id),
    ];
  }

  async refresh(force = false) {
    await super.refresh(force);
    const s = this.server();
    if (!s || !this._hass) return;
    const today = await changeToday(this._hass, s.entities.energy_total);
    if (today !== this.extra.today) {
      this.extra = { today };
      this.schedule();
    }
  }

  render(hass) {
    const s = this.server();
    if (!s) return `<ha-card><div class="empty">This server isn't set up in IPMI any more, or is hidden from the dashboard.</div></ha-card>`;
    const status = serverStatus(hass, s);
    const tab = this.ui.tab || "overview";
    const chips = [
      s.ip_address && ["mdi:lan", s.ip_address],
      ["mdi:clock-outline", `Uptime: ${duration(uptimeSeconds(hass, s))}`],
      s.location && ["mdi:map-marker-outline", `Location: ${s.location}`],
      s.asset_tag && ["mdi:tag-outline", `Asset: ${s.asset_tag}`],
    ].filter(Boolean);
    const action = (key, label, icon, tone) => {
      const a = POWER_ACTIONS.find((p) => p.key === key);
      return this.pressButton(s, { ...a, label, icon, tone }, "action");
    };
    const header = `<div class="header">
      <img src="${esc(s.picture || `${ASSETS}/server.svg`)}" alt="" style="width:200px;max-width:40%;height:70px;object-fit:contain">
      <div class="grow" style="min-width:240px"><div class="row" style="gap:14px"><div class="title">${esc(s.name)}</div>
        <span class="${status.tone}"><span class="dot"></span> ${esc(status.label)}</span></div>
        <div class="muted">${esc([s.manufacturer, s.model].filter(Boolean).join(" ") || "Server")} (IPMI)</div>
        <div class="chips" style="margin-top:10px">${chips.map(([icon, text]) => `<span class="chip"><ha-icon icon="${icon}" style="--mdc-icon-size:16px"></ha-icon>${esc(text)}</span>`).join("")}</div></div>
      <div class="actions" style="flex:1 1 520px;max-width:720px">
        ${action("power_on", "Power On", "mdi:power", "success")}${action("power_off", "Power Off", "mdi:power", "error")}
        ${action("power_cycle", "Power Cycle", "mdi:sync", "info")}${action("shutdown", "Graceful Shutdown", "mdi:power-settings", "")}
        <button class="action" data-action="open" data-url="${esc(s.bmc_url || "")}" ${s.bmc_url ? "" : "disabled"}><ha-icon class="accent" icon="mdi:monitor"></ha-icon><span>Open KVM</span></button>
        ${s.web_url ? `<button class="action" data-action="open" data-url="${esc(s.web_url)}" title="${esc(s.web_url)}"><ha-icon class="accent" icon="mdi:web"></ha-icon><span>Web UI</span></button>` : ""}
      </div></div>`;
    const tabs = ["overview", "hardware", "sensors", "events", "settings"];
    const names = { overview: "Overview", hardware: "Hardware", sensors: "Sensors", events: "Event Log", settings: "Settings" };
    const nav = `<div class="tabs">${tabs.map((t) => `<button class="${t === tab ? "on" : ""}" data-action="ui" data-value='{"tab":"${t}"}'>${names[t]}</button>`).join("")}</div>`;
    const content = { overview: () => this.overview(hass, s), hardware: () => this.hardware(hass, s), sensors: () => this.sensors(hass, s), events: () => this.eventLog(hass, s), settings: () => this.settings(hass, s) }[tab]();
    return `<div class="page">${header}${nav}${content}</div>`;
  }

  overview(hass, s) {
    const temperature = (id, label, icon) => {
      const sensor = findSensor(s, id);
      const value = numberOf(hass, id);
      const limit = sensor?.upper_critical ?? sensor?.upper_non_critical;
      const st = sensor ? sensorStatus(hass, sensor) : { label: "—", tone: "muted" };
      const sub = `${esc(st.label)}${limit !== undefined ? ` (Threshold: ${number(hass, limit, 0)} ${esc(unitOf(hass, id))})` : ""}`;
      const percent = value !== null && limit ? (value / limit) * 100 : value !== null ? value : 0;
      return this.tile(icon, icon === "mdi:chip" ? "success" : "error", id ? esc(shown(hass, id)) : "—", label, sub, { percent, tone: st.tone === "muted" ? "success" : st.tone });
    };
    const fan = fanAverage(hass, s);
    const fanBad = s.fans.some((f) => sensorStatus(hass, f).tone === "error");
    const maxFan = Math.max(0, ...s.fans.map((f) => f.upper_critical || 0)) || 3000;
    const power = stateOf(hass, s.entities.power);
    const today = this.extra.today;
    const tiles = `<div class="tiles">
      ${temperature(s.entities.system_temp, "System Temperature", "mdi:thermometer")}
      ${temperature(s.entities.cpu_temp, "CPU Temperature", "mdi:chip")}
      ${this.tile("mdi:fan", "info", fan === null ? "—" : `${number(hass, fan, 0)} RPM`, "Fan Speed (Avg)", fanBad ? `<span class="error">A fan needs attention</span>` : "Normal", { percent: fan ? (fan / maxFan) * 100 : 0, tone: fanBad ? "error" : "success" })}
      ${this.tile("mdi:lightning-bolt", "warning", esc(shown(hass, s.entities.power_draw)), "Power Consumption", today !== null && today !== undefined ? `Today: ${number(hass, today, 2)} kWh` : s.entities.power_draw ? "" : "Choose a power sensor in Configure", { percent: Math.min(100, (numberOf(hass, s.entities.power_draw) || 0) / 5), tone: "info" })}
      ${this.tile("mdi:power", power?.state === "on" ? "success" : "muted", power ? (power.state === "on" ? "On" : power.state === "off" ? "Off" : "—") : "—", "Power State", power ? `Last changed: ${esc(dateTime(hass, power.last_changed))}` : "")}
    </div>`;
    const tempEntities = [s.entities.system_temp, s.entities.cpu_temp].filter(Boolean).map((id) => ({ entity: id, name: findSensor(s, id)?.name }));
    const charts = `<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr))">
      ${tempEntities.length ? this.slot("temps", { type: "history-graph", title: "System Temperature", hours_to_show: 24, entities: tempEntities }) : ""}
      ${s.fans.length ? this.slot("fans", { type: "history-graph", title: "Fan Speed", hours_to_show: 24, entities: s.fans.map((f) => ({ entity: f.entity_id, name: f.name })) }) : ""}
      ${s.entities.power_draw ? this.slot("power", { type: "history-graph", title: "Power Usage", hours_to_show: 24, entities: [{ entity: s.entities.power_draw, name: "Power Draw" }] }) : ""}
    </div>`;
    const tables = `<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));align-items:start">
      <ha-card><h3 style="margin-bottom:10px">Sensor Readings</h3>${this.sensorTable(hass, s.temperatures, "Sensor")}</ha-card>
      <ha-card><h3 style="margin-bottom:10px">Fan Readings</h3>${this.sensorTable(hass, s.fans, "Fan", "Speed")}
        <h3 style="margin:18px 0 10px">Voltage Readings</h3>${this.sensorTable(hass, s.voltages, "Sensor")}</ha-card>
      <div class="grid" style="align-content:start">${this.deviceInfo(hass, s)}
        <ha-card><h3 style="margin-bottom:12px">Quick Links</h3><div class="actions">
          <button class="btn" data-action="open" data-url="${esc(s.bmc_url || "")}" ${s.bmc_url ? "" : "disabled"}><ha-icon icon="mdi:console"></ha-icon>IPMI Web UI<ha-icon icon="mdi:open-in-new"></ha-icon></button>
          ${s.web_url ? `<button class="btn" data-action="open" data-url="${esc(s.web_url)}"><ha-icon icon="mdi:web"></ha-icon>Web UI<ha-icon icon="mdi:open-in-new"></ha-icon></button>` : ""}
          <button class="btn" data-action="go" data-path="/config/devices/device/${esc(s.device_id)}"><ha-icon icon="mdi:file-document-outline"></ha-icon>Device page</button>
          <button class="btn" data-action="go" data-path="${esc(s.settings_url)}"><ha-icon icon="mdi:cog-outline"></ha-icon>Configure</button></div></ha-card></div>
    </div>`;
    return `${tiles}${charts}${tables}`;
  }

  deviceInfo(hass, s) {
    const rows = [
      ["mdi:factory", "Manufacturer", s.manufacturer],
      ["mdi:developer-board", "Model", s.model],
      ["mdi:chip", "Firmware (BMC)", s.bmc_firmware],
      ["mdi:memory", "Firmware (BIOS)", s.bios_version],
      ["mdi:barcode", "Serial Number", s.serial],
      ["mdi:tag-outline", "Asset Tag", s.asset_tag],
      ["mdi:lan", "IP Address", s.ip_address],
      ["mdi:ethernet", "MAC Address", s.mac_address],
      ["mdi:clock-outline", "Uptime", duration(uptimeSeconds(hass, s))],
      ["mdi:update", "Last Updated", dateTime(hass, stateOf(hass, s.entities.health)?.last_updated)],
    ].filter(([, , value]) => value);
    return `<ha-card><h3 style="margin-bottom:12px">Device Information</h3><div class="kv">
      ${rows.map(([icon, key, value]) => `<span class="k"><ha-icon icon="${icon}"></ha-icon>${key}</span><span>${esc(value)}</span>`).join("")}</div></ha-card>`;
  }

  hardware(hass, s) {
    const extra = [
      ["mdi:counter", "Power-on hours", shown(hass, s.entities.power_on_hours, "")],
      ["mdi:numeric", "IPMI version", s.ipmi_version],
      ["mdi:notebook-outline", "Event log entries", shown(hass, s.entities.event_log_entries, "")],
    ].filter(([, , v]) => v);
    const chassis = s.chassis.length ? `<table><thead><tr><th>Check</th><th>Status</th></tr></thead><tbody>
      ${s.chassis.map((c) => `<tr class="click" data-action="more-info" data-entity="${esc(c.entity_id)}"><td>${esc(stateOf(hass, c.entity_id)?.attributes.friendly_name?.replace(s.name, "").trim() || c.name)}</td><td>${this.statusCell(discreteStatus(hass, c.entity_id))}</td></tr>`).join("")}</tbody></table>` : `<div class="empty small">Chassis status is hidden in Configure</div>`;
    const fanControl = [s.entities.fan_mode, ...s.fan_controls.map((f) => f.entity_id)].filter(Boolean);
    return `<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));align-items:start">
      <div class="grid">${this.deviceInfo(hass, s)}
        ${extra.length ? `<ha-card><h3 style="margin-bottom:12px">BMC</h3><div class="kv">${extra.map(([icon, k, v]) => `<span class="k"><ha-icon icon="${icon}"></ha-icon>${k}</span><span>${esc(v)}</span>`).join("")}</div></ha-card>` : ""}</div>
      <ha-card><h3 style="margin-bottom:10px">Chassis</h3>${chassis}</ha-card>
      <div class="grid">${s.fan_duty.length ? `<ha-card><h3 style="margin-bottom:10px">Fan duty</h3>${this.sensorTable(hass, s.fan_duty, "Header", "Duty")}</ha-card>` : ""}
        ${fanControl.length ? this.slot("fancontrol", { type: "entities", title: "Fan control", entities: fanControl }) : ""}</div>
    </div>`;
  }

  sensors(hass, s) {
    const discrete = s.status.length ? `<table><thead><tr><th>Sensor</th><th>State</th><th>Status</th></tr></thead><tbody>
      ${s.status.map((x) => `<tr class="click" data-action="more-info" data-entity="${esc(x.entity_id)}"><td>${esc(x.name)}</td>
        <td class="small">${esc((stateOf(hass, x.entity_id)?.attributes.states || []).join(", ") || "—")}</td><td>${this.statusCell(discreteStatus(hass, x.entity_id))}</td></tr>`).join("")}</tbody></table>` : `<div class="empty small">Nothing to show</div>`;
    const card = (title, list, label, valueLabel) => `<ha-card><h3 style="margin-bottom:10px">${title}</h3>${this.sensorTable(hass, list, label, valueLabel)}</ha-card>`;
    return `<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));align-items:start">
      ${card("Temperatures", s.temperatures, "Sensor")}${card("Fans", s.fans, "Fan", "Speed")}
      ${card("Voltages", s.voltages, "Sensor")}${card("Power", s.power_readings, "Sensor")}
      <ha-card><h3 style="margin-bottom:10px">Status sensors</h3>${discrete}</ha-card></div>`;
  }

  eventLog(hass, s) {
    const clear = s.entities.clear_event_log;
    return `<ha-card><div class="between" style="margin-bottom:10px"><h2>Event Log</h2>
      ${clear ? `<button class="btn" data-action="press" data-entity="${esc(clear)}" data-title="Clear the event log of ${esc(s.name)}?" data-confirm="Every entry in the BMC's event log will be deleted."><ha-icon icon="mdi:delete-sweep-outline"></ha-icon>Clear event log</button>` : ""}</div>
      ${s.events.length ? `<div style="overflow-x:auto"><table><thead><tr><th>Time</th><th>Type</th><th>Sensor</th><th>Event</th></tr></thead><tbody>
      ${s.events.map((e) => {
        const tone = eventTone(e);
        return `<tr><td>${esc(dateTime(hass, e.time))}</td><td><span class="status ${tone.tone}"><ha-icon icon="${tone.icon}"></ha-icon><span style="color:var(--ipmi-text)">${esc(tone.kind)}</span></span></td>
          <td>${esc(e.sensor || "—")}</td><td>${esc(e.event || "")}${e.deasserted ? " (cleared)" : ""}</td></tr>`;
      }).join("")}</tbody></table></div><div class="muted small" style="margin-top:10px">The newest ${s.events.length} entries.</div>` : `<div class="empty">The event log is empty, or hidden in Configure</div>`}</ha-card>`;
  }

  settings(hass, s) {
    const e = s.entities;
    const controls = [e.power_switch, e.boot_device, e.power_restore_policy, e.identify].filter(Boolean);
    const buttons = [e.diagnostic_interrupt, e.reset_bmc].filter(Boolean);
    return `<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));align-items:start">
      ${controls.length ? this.slot("controls", { type: "entities", title: "Controls", entities: controls }) : `<ha-card><div class="empty">Advanced controls are hidden in Configure</div></ha-card>`}
      <ha-card><h3 style="margin-bottom:12px">Maintenance</h3><div class="actions">
        ${e.diagnostic_interrupt ? `<button class="btn" data-action="press" data-entity="${esc(e.diagnostic_interrupt)}" data-title="Send a diagnostic interrupt to ${esc(s.name)}?" data-confirm="This sends an NMI, which usually crashes the operating system so it writes a crash dump."><ha-icon icon="mdi:alert-octagon-outline"></ha-icon>Diagnostic interrupt (NMI)</button>` : ""}
        ${e.reset_bmc ? `<button class="btn" data-action="press" data-entity="${esc(e.reset_bmc)}" data-title="Restart the BMC of ${esc(s.name)}?" data-confirm="The BMC (not the server) restarts and doesn't answer for a minute or two."><ha-icon icon="mdi:restart"></ha-icon>Restart BMC</button>` : ""}
        ${buttons.length ? "" : `<span class="muted small">These are disabled; turn them on in the device page if you need them.</span>`}
        <button class="btn" data-action="go" data-path="${esc(s.settings_url)}"><ha-icon icon="mdi:cog-outline"></ha-icon>Configure IPMI</button></div>
        <div class="muted small" style="margin-top:12px">Configure chooses what this server shows, how often it's read, and the dashboard's power, energy, uptime, location, asset tag and picture.</div></ha-card>
    </div>`;
  }
}

// ------------------------------------------------------------------------------------------------------------------
// Applications: TrueNAS Apps
// ------------------------------------------------------------------------------------------------------------------
const APP_STATES = {
  running: { label: "Running", tone: "success" },
  stopped: { label: "Stopped", tone: "error" },
  crashed: { label: "Crashed", tone: "error" },
  deploying: { label: "Deploying", tone: "warning" },
  stopping: { label: "Stopping", tone: "warning" },
};

class IpmiAppsCard extends IpmiCard {
  truenas() {
    const list = this.model?.truenas || [];
    return list.find((t) => t.entry_id === this.config.entry_id) || list[0] || null;
  }

  watched() {
    const t = this.truenas();
    if (!t) return [];
    const system = t.system;
    return [
      ...t.apps.flatMap((a) => [a.status, a.cpu, a.memory, a.network_rx, a.network_tx, a.update, a.switch]),
      system.cpu, system.memory_usage, system.memory_used, ...system.pools.map((p) => p.entity_id),
    ];
  }

  async refresh(force = false) {
    await super.refresh(force);
    const t = this.truenas();
    if (!t || !this._hass) return;
    const events = await logbook(this._hass, t.apps.map((a) => a.status), 24);
    const key = JSON.stringify(events.slice(-8).map((e) => [e.when, e.entity_id]));
    if (key !== this.eventsKey) {
      this.eventsKey = key;
      this.extra = { events: events.slice(-8).reverse() };
      this.schedule();
    }
  }

  appState(hass, app) {
    const value = stateOf(hass, app.status)?.state;
    return APP_STATES[value] || { label: value ? value[0].toUpperCase() + value.slice(1) : "Unknown", tone: "muted" };
  }

  hasUpdate(hass, app) {
    return isOn(hass, app.update);
  }

  render(hass) {
    const t = this.truenas();
    if (!t) return `<ha-card><div class="empty">TrueNAS Apps isn't set up.</div></ha-card>`;
    const apps = t.apps;
    const sys = t.system;
    const running = apps.filter((a) => stateOf(hass, a.status)?.state === "running").length;
    const stopped = apps.filter((a) => ["stopped", "crashed"].includes(stateOf(hass, a.status)?.state)).length;
    const updates = apps.filter((a) => this.hasUpdate(hass, a));
    const memUsed = inBase(hass, sys.memory_used);
    const memPct = numberOf(hass, sys.memory_usage);
    const memTotal = memUsed !== null && memPct ? memUsed / (memPct / 100) : null;
    const cpu = numberOf(hass, sys.cpu);
    const appCpu = apps.map((a) => numberOf(hass, a.cpu)).filter((v) => v !== null);
    const appMem = apps.map((a) => inBase(hass, a.memory)).filter((v) => v !== null);

    const header = `<div class="tiles compact" style="grid-template-columns:minmax(260px,1.6fr) repeat(auto-fit,minmax(140px,1fr))">
      <ha-card class="tile"><ha-icon class="info" icon="mdi:cube-outline" style="--mdc-icon-size:52px"></ha-icon><div>
        <div class="value" style="font-size:1.5rem">Homelab Applications</div><div class="sub" style="white-space:normal">${esc(t.name)} | Containerized Services | All-in-one View</div>
        <div class="row" style="margin-top:8px;gap:6px"><button class="btn small" data-action="open" data-url="${esc(t.web_url || "")}" ${t.web_url ? "" : "disabled"}><ha-icon icon="mdi:open-in-new"></ha-icon>TrueNAS</button>
        <button class="btn small" data-action="truenas-url" data-entry="${esc(t.entry_id)}" data-url="${esc(t.web_url || "")}" title="Set TrueNAS's web address" aria-label="Set TrueNAS's web address"><ha-icon icon="mdi:link-edit"></ha-icon></button></div></div></ha-card>
      ${this.tile("mdi:cube-outline", "info", apps.length, "Total Apps", `${updates.length} with updates`)}
      ${this.tile("mdi:check-circle", "success", running, "Running", apps.length ? `${Math.round((running / apps.length) * 100)}% healthy` : "")}
      ${this.tile("mdi:close-circle", "error", stopped, "Stopped", apps.length ? `${Math.round((stopped / apps.length) * 100)}%` : "")}
      ${this.tile("mdi:memory", "info", memUsed !== null ? bytes(memUsed) : appMem.length ? bytes(appMem.reduce((a, b) => a + b, 0)) : "—", "RAM Usage", memTotal ? `of ${bytes(memTotal)} (${number(hass, memPct, 0)}%)` : "All apps")}
      ${this.tile("mdi:chip", "success", cpu !== null ? `${number(hass, cpu, 1)}%` : appCpu.length ? `${number(hass, appCpu.reduce((a, b) => a + b, 0), 1)}%` : "—", "CPU Usage", cpu !== null ? "TrueNAS" : "Across all apps")}
      ${this.tile("mdi:download", "warning", updates.length, "Updates", updates.length ? "Ready to install" : "All up to date")}
    </div>`;

    const filter = this.ui.filter || "all";
    const categories = t.categories || [];
    const category = categories.some((c) => c.name === this.ui.category) ? this.ui.category : null;
    const sideButton = (on, value, icon, label, count) => `
        <button class="side ${on ? "on" : ""}" data-action="ui" data-value='${esc(JSON.stringify({ category: value }))}'><ha-icon icon="${esc(icon)}"></ha-icon><span class="grow">${esc(label)}</span><span class="count">${count}</span></button>`;
    const left = `<div class="grid" style="align-content:start"><ha-card><h3 style="margin-bottom:10px">Categories</h3>
      ${sideButton(!category, null, "mdi:cube-outline", "All Applications", apps.length)}
      ${categories.map((c) => sideButton(category === c.name, c.name, c.icon, c.name, apps.filter((a) => a.category === c.name).length)).join("")}</ha-card>
      ${sys.pools.length ? `<ha-card><h3 style="margin-bottom:10px">Storage</h3>${sys.pools.map((p) => {
        const used = numberOf(hass, p.entity_id);
        const tone = used === null ? "muted" : used >= 90 ? "error" : used >= 80 ? "warning" : "success";
        return `<div class="click" data-action="more-info" data-entity="${esc(p.entity_id)}" style="margin-bottom:10px;cursor:pointer"><div class="between small"><span>${esc(p.name)}</span><span>${used === null ? "—" : `${number(hass, used, 1)}%`}</span></div><div class="bar ${tone}"><span style="width:${used || 0}%"></span></div></div>`;
      }).join("")}</ha-card>` : ""}</div>`;

    const search = (this.ui.search || "").toLowerCase();
    const sort = this.ui.sort || "name";
    let list = apps.filter((a) => {
      const state = stateOf(hass, a.status)?.state;
      if (filter === "running" && state !== "running") return false;
      if (filter === "stopped" && !["stopped", "crashed"].includes(state)) return false;
      if (filter === "updates" && !this.hasUpdate(hass, a)) return false;
      if (category && a.category !== category) return false;
      return !search || a.name.toLowerCase().includes(search);
    });
    const net = (a) => (inBase(hass, a.network_rx) || 0) + (inBase(hass, a.network_tx) || 0);
    const by = { name: (a, b) => a.name.localeCompare(b.name), cpu: (a, b) => (numberOf(hass, b.cpu) || 0) - (numberOf(hass, a.cpu) || 0), memory: (a, b) => (inBase(hass, b.memory) || 0) - (inBase(hass, a.memory) || 0), network: (a, b) => net(b) - net(a) };
    list = [...list].sort(by[sort] || by.name);
    const appView = this.ui.appView || "cards";
    const center = `<ha-card><div class="between" style="margin-bottom:12px"><h2>Applications</h2>
      <div class="row"><span class="muted small">View:</span><div class="seg">
      <button class="${appView === "cards" ? "on" : ""}" data-action="ui" data-value='{"appView":"cards"}'><ha-icon icon="mdi:view-grid-outline"></ha-icon>Cards</button>
      <button class="${appView === "list" ? "on" : ""}" data-action="ui" data-value='{"appView":"list"}'><ha-icon icon="mdi:view-list"></ha-icon>List</button></div></div></div>
      <div class="between" style="margin-bottom:14px"><input type="search" placeholder="Search applications…" data-ui-input="search" data-focus="search" value="${esc(this.ui.search || "")}" style="flex:1;min-width:180px">
        <div class="seg">${["all", "running", "stopped", "updates"].map((k) => `<button class="${filter === k ? "on" : ""}" data-action="ui" data-value='{"filter":"${k}"}'>${{ all: "All", running: "Running", stopped: "Stopped", updates: "Update Available" }[k]}</button>`).join("")}</div>
        <select data-ui="sort" aria-label="Sort by">${[["name", "Name"], ["cpu", "CPU"], ["memory", "Memory"], ["network", "Network"]].map(([k, l]) => `<option value="${k}" ${sort === k ? "selected" : ""}>Sort by: ${l}</option>`).join("")}</select></div>
      ${!list.length ? `<div class="empty">No applications match</div>` : `<div class="appscroll" data-scroll="apps-${esc(appView)}">${appView === "list" ? this.appTable(hass, list, t) : `<div class="apps">${list.map((a) => this.appCard(hass, a, t)).join("")}</div>`}</div>`}</ha-card>`;

    const tabKey = this.ui.top || "cpu";
    const topValue = { cpu: (a) => numberOf(hass, a.cpu), memory: (a) => inBase(hass, a.memory), network: (a) => net(a) };
    const top = apps.map((a) => ({ a, v: topValue[tabKey](a) })).filter((x) => x.v !== null).sort((x, y) => y.v - x.v).slice(0, 5);
    const topMax = Math.max(...top.map((x) => x.v), 0) || 1;
    const topText = (v) => (tabKey === "cpu" ? `${number(hass, v, 1)}%` : tabKey === "memory" ? bytes(v) : rate(v));
    const right = `<div class="grid" style="align-content:start">
      <ha-card><h3 style="margin-bottom:14px">Resource Usage</h3><div class="row" style="justify-content:space-around;flex-wrap:wrap">
        ${this.donut(cpu ?? (appCpu.length ? appCpu.reduce((a, b) => a + b, 0) : null), "CPU", "of TrueNAS", "var(--ipmi-success)")}
        ${this.donut(memPct, "Memory", memUsed !== null && memTotal ? `${bytes(memUsed)} / ${bytes(memTotal)}` : "", "var(--ipmi-success)")}</div></ha-card>
      <ha-card><h3 style="margin-bottom:12px">Top Resource Usage</h3><div class="seg" style="width:100%;margin-bottom:12px">
        ${["cpu", "memory", "network"].map((k) => `<button style="flex:1;justify-content:center" class="${tabKey === k ? "on" : ""}" data-action="ui" data-value='{"top":"${k}"}'>${{ cpu: "CPU", memory: "Memory", network: "Network" }[k]}</button>`).join("")}</div>
        ${top.length ? top.map((x) => `<div class="toprow" data-key="${esc(x.a.name)}">${this.appIcon(hass, x.a, 22)}<span class="grow small">${esc(x.a.name)}</span><span class="small" style="width:70px;text-align:right">${topText(x.v)}</span>
          <div class="bar" style="width:38%;margin:0"><span style="width:${(x.v / topMax) * 100}%;background:var(--ipmi-error)"></span></div></div>`).join("") : `<div class="empty small">No usage figures</div>`}</ha-card>
      <ha-card><div class="between" style="margin-bottom:10px"><h3>Updates Available (${updates.length})</h3></div>
        ${updates.length ? updates.map((a) => {
          const st = stateOf(hass, a.update);
          return `<div class="toprow">${this.appIcon(hass, a, 22)}<span class="grow small">${esc(a.name)}</span>
            <span class="small muted">${esc(st.attributes.installed_version || "")} → ${esc(st.attributes.latest_version || "")}</span>
            <button class="btn small" title="Install" data-action="service" data-value="update.install" data-entity="${esc(a.update)}" data-title="Update ${esc(a.name)}?" data-confirm="TrueNAS will install version ${esc(st.attributes.latest_version || "")} of ${esc(a.name)}; it restarts while it updates."><ha-icon icon="mdi:download"></ha-icon></button></div>`;
        }).join("") : `<div class="empty small">Every app is up to date</div>`}</ha-card></div>`;

    const interfaces = sys.interfaces.map((i) => ({ entity: i.entity_id, name: i.name.replace(/_(rx|tx)$/, (m, d) => (d === "rx" ? " in" : " out")) }));
    const charts = `<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));align-items:start">
      ${sys.cpu ? this.slot("cpu", { type: "history-graph", title: "CPU Usage", hours_to_show: 6, entities: [{ entity: sys.cpu, name: "CPU" }] }) : ""}
      ${sys.memory_used ? this.slot("mem", { type: "history-graph", title: "Memory Usage", hours_to_show: 6, entities: [{ entity: sys.memory_used, name: "Memory used" }] }) : ""}
      ${interfaces.length ? this.slot("net", { type: "history-graph", title: "Network I/O", hours_to_show: 6, entities: interfaces }) : ""}
      ${this.appEvents(hass, t)}</div>`;

    return `<div class="page">${header}<div class="layout">${left}${center}${right}</div>${charts}</div>`;
  }

  css() {
    return `.layout { display: grid; grid-template-columns: 220px minmax(0, 1fr) 320px; gap: var(--ipmi-gap); align-items: start; }
      @media (max-width: 1300px) { .layout { grid-template-columns: 200px minmax(0, 1fr); } .layout > :last-child { grid-column: 1 / -1; } }
      @media (max-width: 800px) { .layout { grid-template-columns: 1fr; } }
      .side { display: flex; width: 100%; align-items: center; gap: 10px; border: 0; background: none; padding: 9px 10px; border-radius: 8px; text-align: left; }
      .side.on { background: color-mix(in srgb, var(--ipmi-accent) 15%, transparent); color: var(--ipmi-accent); }
      .side ha-icon { --mdc-icon-size: 20px; }
      .count { font-size: .8rem; background: var(--ipmi-surface); padding: 1px 8px; border-radius: 10px; color: var(--ipmi-muted); }
      .apps { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; }
      .app { border: 1px solid var(--ipmi-line); border-radius: 12px; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
      .app .name { font-weight: 600; cursor: pointer; }
      .appscroll { overflow: auto; scrollbar-gutter: stable; }
      .appscroll thead th { position: sticky; top: 0; z-index: 1; }
      .applist .name { font-weight: 600; cursor: pointer; white-space: nowrap; } .applist td { vertical-align: middle; white-space: nowrap; }
      .tiles .tile .btn ha-icon, .tiles.compact .tile .btn ha-icon { --mdc-icon-size: 18px; }
      .app .facts { display: grid; grid-template-columns: 1fr auto; gap: 4px; font-size: .88rem; }
      .app .facts span:nth-child(odd) { color: var(--ipmi-muted); }
      .app .buttons { display: flex; gap: 6px; }
      .app .buttons .btn { flex: 1; padding: 5px 6px; font-size: .82rem; }
      .appicon { border-radius: 50%; object-fit: cover; background: var(--ipmi-surface); flex: none; display: inline-flex; align-items: center; justify-content: center; }
      .toprow { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
      .donut { text-align: center; }
      .donut .v { font-size: 1.3rem; font-weight: 600; }`;
  }

  appIcon(hass, app, size) {
    const picture = stateOf(hass, app.update)?.attributes.entity_picture;
    if (picture) return `<img class="appicon" src="${esc(picture)}" alt="" onerror="this.style.visibility='hidden'" style="width:${size}px;height:${size}px">`;
    return `<span class="appicon" style="width:${size}px;height:${size}px"><ha-icon icon="mdi:cube-outline" style="--mdc-icon-size:${Math.round(size * 0.6)}px"></ha-icon></span>`;
  }

  /** Show at most APPS_SHOWN apps (cards or rows); the rest scroll inside the box, so the columns stay even. */
  afterRender() {
    const box = this.shadowRoot.querySelector(".appscroll");
    if (!box) return;
    const items = box.querySelectorAll(".app, tbody tr");
    box.style.maxHeight = "";
    if (items.length > APPS_SHOWN) {
      const last = items[APPS_SHOWN - 1].getBoundingClientRect();
      const height = last.bottom - box.getBoundingClientRect().top + box.scrollTop;
      if (height > 0) box.style.maxHeight = `${Math.ceil(height) + 4}px`;
    }
    if (!this.resizer) {
      this.resizer = new ResizeObserver(() => this.afterRender());
      this.resizer.observe(this);
    }
  }

  appParts(hass, a, t, small = false) {
    const state = this.appState(hass, a);
    const value = stateOf(hass, a.status)?.state;
    const rx = inBase(hass, a.network_rx);
    const tx = inBase(hass, a.network_tx);
    const network = rx === null && tx === null ? "—" : rate((rx || 0) + (tx || 0));
    const menuKey = `app-${a.device_id}`;
    const running = value === "running";
    const toggle = a.switch
      ? `<button class="btn ${running ? "" : "primary"}" data-action="toggle" data-entity="${esc(a.switch)}" data-title="${running ? `Stop ${esc(a.name)}?` : ""}" data-confirm="${running ? `${esc(a.name)} will stop until you start it again.` : ""}"><ha-icon icon="${running ? "mdi:stop" : "mdi:play"}"></ha-icon>${running ? "Stop" : "Start"}</button>`
      : "";
    const logs = t.has_logs ? `<button class="btn" data-action="logs" data-device="${esc(a.device_id)}" data-name="${esc(a.name)}" ${["running", "deploying", "crashed"].includes(value) ? "" : "disabled"}><ha-icon icon="mdi:text-box-outline"></ha-icon>Logs</button>` : "";
    const items = [
      a.restart && `<button data-action="press" data-entity="${esc(a.restart)}" data-title="Restart ${esc(a.name)}?" data-confirm="${esc(a.name)} stops and starts again."><ha-icon icon="mdi:restart"></ha-icon>Restart</button>`,
      a.recreate && `<button data-action="press" data-entity="${esc(a.recreate)}" data-title="Force recreate ${esc(a.name)}?" data-confirm="TrueNAS rebuilds ${esc(a.name)}'s containers; it's down while that happens."><ha-icon icon="mdi:autorenew"></ha-icon>Force recreate</button>`,
      a.update && this.hasUpdate(hass, a) && `<button data-action="service" data-value="update.install" data-entity="${esc(a.update)}" data-title="Update ${esc(a.name)}?" data-confirm="TrueNAS installs the new version; ${esc(a.name)} restarts while it updates."><ha-icon icon="mdi:download"></ha-icon>Install update</button>`,
      `<button data-action="more-info" data-entity="${esc(a.status || a.switch || "")}"><ha-icon icon="mdi:information-outline"></ha-icon>Details</button>`,
    ].filter(Boolean);
    const menu = `<div class="menu"><button class="btn small" style="border:0" data-action="menu" data-value="${esc(menuKey)}" aria-label="More"><ha-icon icon="mdi:dots-vertical"></ha-icon></button>
        ${this.ui.menu === menuKey ? `<div class="items right">${items.join("")}</div>` : ""}</div>`;
    const status = `<span class="small ${state.tone}"><span class="dot"></span> ${esc(state.label)}${this.hasUpdate(hass, a) ? ` <span class="warning">· update</span>` : ""}</span>`;
    const cpu = a.cpu ? esc(shown(hass, a.cpu)) : "—";
    const ram = a.memory ? bytes(inBase(hass, a.memory)) : "—";
    // In the list, the buttons are icons (named by their tooltip) so a row fits
    const shrink = (html) =>
      small
        ? html
            .replaceAll('class="btn ', 'class="btn small ')
            .replaceAll('class="btn"', 'class="btn small"')
            .replace(/(<button[^>]*?)>(<ha-icon[^>]*><\/ha-icon>)([^<]+)<\/button>/g, '$1 title="$3" aria-label="$3">$2</button>')
        : html;
    return { status, cpu, ram, network, toggle: shrink(toggle), logs: shrink(logs), menu };
  }

  appCard(hass, a, t) {
    const p = this.appParts(hass, a, t);
    return `<div class="app" data-key="${esc(a.name)}"><div class="row">${this.appIcon(hass, a, 40)}<div class="grow">
        <div class="name" data-action="more-info" data-entity="${esc(a.status || "")}">${esc(a.name)}</div>
        <div>${p.status}</div></div>${p.menu}</div>
      <div class="facts"><span>CPU</span><span>${p.cpu}</span><span>RAM</span><span>${p.ram}</span><span>Network</span><span>${p.network}</span></div>
      <div class="buttons">${p.toggle}${p.logs}</div></div>`;
  }

  appTable(hass, list, t) {
    return `<div><table class="applist"><thead><tr><th>Application</th><th>Status</th><th>Category</th><th>CPU</th><th>RAM</th><th>Network</th><th></th></tr></thead><tbody>
      ${list.map((a) => {
        const p = this.appParts(hass, a, t, true);
        return `<tr data-key="${esc(a.name)}"><td><div class="row" style="gap:10px">${this.appIcon(hass, a, 28)}<span class="name" data-action="more-info" data-entity="${esc(a.status || "")}">${esc(a.name)}</span></div></td>
          <td>${p.status}</td><td class="muted">${esc(a.category || "")}</td><td>${p.cpu}</td><td>${p.ram}</td><td>${p.network}</td>
          <td><div class="row" style="justify-content:flex-end;gap:6px;flex-wrap:nowrap">${p.toggle}${p.logs}${p.menu}</div></td></tr>`;
      }).join("")}</tbody></table></div>`;
  }

  donut(percent, label, sub, color) {
    const p = percent === null || percent === undefined ? 0 : Math.max(0, Math.min(100, percent));
    const r = 46;
    const c = 2 * Math.PI * r;
    return `<div class="donut"><svg width="120" height="120" viewBox="0 0 120 120" aria-hidden="true">
      <circle cx="60" cy="60" r="${r}" fill="none" stroke="var(--ipmi-surface)" stroke-width="10"></circle>
      <circle cx="60" cy="60" r="${r}" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round" stroke-dasharray="${(p / 100) * c} ${c}" transform="rotate(-90 60 60)"></circle>
      <text x="60" y="58" text-anchor="middle" font-size="19" font-weight="600" fill="currentColor">${percent === null || percent === undefined ? "—" : `${round(percent, 1)}%`}</text>
      <text x="60" y="78" text-anchor="middle" font-size="12" fill="currentColor" opacity=".7">${esc(label)}</text></svg>
      <div class="small muted">${esc(sub)}</div></div>`;
  }

  appEvents(hass, t) {
    const byEntity = Object.fromEntries(t.apps.map((a) => [a.status, a]));
    const events = (this.extra.events || []).filter((e) => byEntity[e.entity_id]);
    return `<ha-card><h3 style="margin-bottom:10px">Recent Application Events</h3>
      ${events.length ? `<table><thead><tr><th>Time</th><th>App</th><th>Event</th></tr></thead><tbody>
      ${events.map((e) => {
        const app = byEntity[e.entity_id];
        const st = APP_STATES[e.state] || { label: e.state, tone: "muted" };
        return `<tr><td>${esc(dateTime(hass, new Date(e.when * 1000)))}</td><td><span class="row" style="gap:8px">${this.appIcon(hass, app, 18)}${esc(app.name)}</span></td>
          <td class="${st.tone}">${esc(st.label)}</td></tr>`;
      }).join("")}</tbody></table>` : `<div class="empty small">No app changes in the last 24 hours</div>`}</ha-card>`;
  }

  async onAction(action, data) {
    if (action === "truenas-url") {
      this.urlEntry = data.entry;
      this.showDialog(
        "TrueNAS web address",
        `Where the TrueNAS button opens TrueNAS's web interface. Leave it empty to use the address TrueNAS Apps connects to.
        <input type="url" id="truenas-url" placeholder="https:// and TrueNAS's address or name" value="${esc(data.url || "")}" style="width:100%;margin-top:12px;box-sizing:border-box">
        <div class="error small" id="truenas-url-error" style="margin-top:6px"></div>`,
        false, false,
        `<button class="btn" data-action="close">Cancel</button><button class="btn primary" data-action="truenas-url-save">Save</button>`,
      );
      return;
    }
    if (action === "truenas-url-save") {
      const input = this.shadowRoot.getElementById("truenas-url");
      try {
        await this._hass.callWS({ type: "ipmi/dashboard/truenas_url", entry_id: this.urlEntry, url: input?.value || "" });
        this.closeDialog();
        cache.at = 0;
        this.refresh(true);
      } catch (error) {
        const message = this.shadowRoot.getElementById("truenas-url-error");
        if (message) message.textContent = error?.message || String(error);
      }
      return;
    }
    if (action !== "logs") return;
    this.showDialog(`Logs: ${data.name}`, "Reading the latest 100 lines from TrueNAS…", false, true);
    try {
      const result = await this._hass.callWS({
        type: "call_service",
        domain: "truenas_apps",
        service: "get_logs",
        service_data: { device_id: data.device, lines: 100 },
        return_response: true,
      });
      const containers = result?.response?.containers || [];
      const text = containers.map((c) => `── ${c.service || c.id} ──\n${(c.lines || []).map((line) => (typeof line === "string" ? line : line?.message ?? "")).join("\n") || "(no lines)"}`).join("\n\n");
      this.showDialog(`Logs: ${data.name}`, `<pre>${esc(text || "No log lines")}</pre>`, false, true);
    } catch (error) {
      this.showDialog(`Logs: ${data.name}`, esc(error?.message || error), false, true);
    }
  }
}

// ------------------------------------------------------------------------------------------------------------------
// The dashboard strategy: Overview, one tab per server, and Applications when TrueNAS Apps is set up
// ------------------------------------------------------------------------------------------------------------------
class IpmiHomelabStrategy extends HTMLElement {
  static async generate(config, hass) {
    let model;
    try {
      model = await fetchModel(hass, true);
    } catch (error) {
      return { title: "Home Lab", views: [{ title: "Home Lab", cards: [{ type: "markdown", content: `Couldn't read IPMI: ${error?.message || error}` }] }] };
    }
    const used = new Set(["overview", "applications"]);
    const views = [{ title: "Overview", path: "overview", type: "panel", cards: [{ type: "custom:ipmi-overview-card" }] }];
    for (const server of model.servers) {
      let path = slug(server.name);
      while (used.has(path)) path = `${path}-2`;
      used.add(path);
      views.push({ title: server.name, path, type: "panel", cards: [{ type: "custom:ipmi-server-card", entry_id: server.entry_id }] });
    }
    for (const truenas of model.truenas) {
      const path = model.truenas.length > 1 ? `applications-${slug(truenas.name)}` : "applications";
      views.push({ title: model.truenas.length > 1 ? `Applications (${truenas.name})` : "Applications", path, type: "panel", cards: [{ type: "custom:ipmi-apps-card", entry_id: truenas.entry_id }] });
    }
    return { title: "Home Lab", views };
  }
}

// ------------------------------------------------------------------------------------------------------------------
// Register everything, and create the dashboard once
// ------------------------------------------------------------------------------------------------------------------
const define = (name, element) => {
  if (!customElements.get(name)) customElements.define(name, element);
};
define("ipmi-overview-card", IpmiOverviewCard);
define("ipmi-server-card", IpmiServerCard);
define("ipmi-apps-card", IpmiAppsCard);
define("ll-strategy-dashboard-ipmi-homelab", IpmiHomelabStrategy);

window.customCards = window.customCards || [];
for (const [type, name, description] of [
  ["ipmi-overview-card", "IPMI: Home Lab overview", "Every IPMI server at a glance"],
  ["ipmi-server-card", "IPMI: server", "One IPMI server in detail (set entry_id)"],
  ["ipmi-apps-card", "IPMI: applications", "TrueNAS Apps' applications"],
]) {
  if (!window.customCards.some((c) => c.type === type)) window.customCards.push({ type, name, description });
}
window.customStrategies = window.customStrategies || [];
if (!window.customStrategies.some((s) => s.type === "ipmi-homelab")) {
  window.customStrategies.push({ type: "ipmi-homelab", strategyType: "dashboard", name: "Home Lab (IPMI)", description: "Your IPMI servers and TrueNAS apps" });
}

/** Once an admin has Home Assistant open, make the Home Lab dashboard (only the first time; see dashboard.py). */
async function createDashboard() {
  let hass = null;
  for (let tries = 0; tries < 120 && !hass?.connection; tries += 1) {
    hass = document.querySelector("home-assistant")?.hass;
    if (!hass?.connection) await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  if (!hass?.connection || !hass.user?.is_admin) return;
  const model = await hass.callWS({ type: "ipmi/dashboard" });
  if (model.created || !model.servers.length) return;
  const dashboards = await hass.callWS({ type: "lovelace/dashboards/list" });
  if (!dashboards.some((d) => d.url_path === DASHBOARD_URL)) {
    await hass.callWS({
      type: "lovelace/dashboards/create",
      url_path: DASHBOARD_URL,
      title: "Home Lab",
      icon: "mdi:server-network",
      require_admin: true,
      show_in_sidebar: true,
      mode: "storage",
    });
    await hass.callWS({ type: "lovelace/config/save", url_path: DASHBOARD_URL, config: { strategy: { type: "custom:ipmi-homelab" } } });
  }
  await hass.callWS({ type: "ipmi/dashboard/created", url_path: DASHBOARD_URL });
}

createDashboard().catch((error) => console.debug("IPMI: the Home Lab dashboard wasn't created", error));
