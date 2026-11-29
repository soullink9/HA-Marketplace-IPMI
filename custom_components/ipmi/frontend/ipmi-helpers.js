/*
 * The Home Lab dashboard's pure helpers: formatting values, and working out a server's or sensor's status from its
 * entities' states. No DOM and no network, so tests/frontend/ can import them under Node (node --test) as well as
 * ipmi-dashboard.js in the browser. `hass` here is only read: its states, locale and formatEntityState.
 */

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


function slug(text) {
  return String(text || "server").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "server";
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
  // "non-critical" names the warning limit, so it mustn't count as "critical"
  const severe = text.replace(/non-critical/g, "");
  if (/critical|fail|lost|error|non-recoverable|thermtrip/.test(severe)) return { icon: "mdi:alert-circle", tone: "error", kind: "Critical" };
  if (/warning|non-critical|prochot|threshold/.test(text)) return { icon: "mdi:alert", tone: "warning", kind: "Warning" };
  if (/power|ac |restor/.test(text)) return { icon: "mdi:power", tone: "success", kind: "Power" };
  return { icon: "mdi:information-outline", tone: "info", kind: "Sensor" };
}

export {
  ESCAPES,
  esc,
  stateOf,
  numberOf,
  isOn,
  unitOf,
  usable,
  shown,
  round,
  number,
  average,
  duration,
  bytes,
  rate,
  SCALE,
  inBase,
  dateTime,
  slug,
  serverStatus,
  fanAverage,
  uptimeSeconds,
  sensorStatus,
  discreteStatus,
  findSensor,
  POWER_ACTIONS,
  eventTone,
};
