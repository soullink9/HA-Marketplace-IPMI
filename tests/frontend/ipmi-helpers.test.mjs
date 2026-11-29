// The Home Lab dashboard's pure helpers (custom_components/ipmi/frontend/ipmi-helpers.js), under Node's own test
// runner: node --test tests/frontend/   (no npm packages, no browser)
import assert from "node:assert/strict";
import { test } from "node:test";

import * as helpers from "../../custom_components/ipmi/frontend/ipmi-helpers.js";

/** A stand-in for Home Assistant's `hass` object: only what the helpers read. */
function fakeHass(states) {
  const full = {};
  for (const [id, value] of Object.entries(states)) {
    full[id] = typeof value === "object" ? value : { state: value, attributes: {} };
  }
  return { states: full, locale: { language: "en" } };
}

test("esc keeps text from becoming markup", () => {
  assert.equal(helpers.esc(`<b a="1">'&'</b>`), "&lt;b a=&quot;1&quot;&gt;&#39;&amp;&#39;&lt;/b&gt;");
  assert.equal(helpers.esc(null), "");
});

test("numbers from states: unavailable, unknown and text count as missing", () => {
  const hass = fakeHass({ "sensor.a": "47.5", "sensor.b": "unavailable", "sensor.c": "unknown", "sensor.d": "n/a" });
  assert.equal(helpers.numberOf(hass, "sensor.a"), 47.5);
  for (const id of ["sensor.b", "sensor.c", "sensor.d", "sensor.missing", undefined]) {
    assert.equal(helpers.numberOf(hass, id), null, String(id));
  }
  assert.equal(helpers.usable(hass, "sensor.a"), true);
  assert.equal(helpers.usable(hass, "sensor.b"), false);
});

test("round, average and number formatting", () => {
  assert.equal(helpers.round(1.25, 1), 1.3);
  assert.equal(helpers.round(Number.NaN), null);
  assert.equal(helpers.average([1, null, 3, Number.POSITIVE_INFINITY]), 2);
  assert.equal(helpers.average([]), null);
  assert.equal(helpers.number(fakeHass({}), 1234.56, 1), "1,234.6");
  assert.equal(helpers.number(fakeHass({}), null), "—");
});

test("durations, sizes and rates", () => {
  assert.equal(helpers.duration(2 * 86400 + 14 * 3600 + 5), "2d 14h");
  assert.equal(helpers.duration(3 * 3600 + 12 * 60), "3h 12m");
  assert.equal(helpers.duration(8 * 60), "8m");
  assert.equal(helpers.duration(-1), "—");
  assert.equal(helpers.bytes(512), "512 B");
  assert.equal(helpers.bytes(1536), "1.5 KB");
  assert.equal(helpers.bytes(200 * 1024 ** 3), "200 GB");
  assert.equal(helpers.rate(125000), "1 Mbps");
  assert.equal(helpers.rate(null), "—");
});

test("inBase converts data sizes and rates to bytes", () => {
  const hass = fakeHass({
    "sensor.mem": { state: "2", attributes: { unit_of_measurement: "MiB" } },
    "sensor.rx": { state: "8", attributes: { unit_of_measurement: "Mbit/s" } },
  });
  assert.equal(helpers.inBase(hass, "sensor.mem"), 2 * 1024 ** 2);
  assert.equal(helpers.inBase(hass, "sensor.rx"), 1e6);
});

test("slug makes a safe path part", () => {
  assert.equal(helpers.slug("X570D4U-2L2T (192.0.2.20)"), "x570d4u-2l2t-192-0-2-20");
  assert.equal(helpers.slug("***"), "server");
});

test("server status follows the power entity", () => {
  const server = { entities: { power: "binary_sensor.p" }, fans: [] };
  assert.equal(helpers.serverStatus(fakeHass({ "binary_sensor.p": "on" }), server).key, "on");
  assert.equal(helpers.serverStatus(fakeHass({ "binary_sensor.p": "off" }), server).key, "off");
  assert.equal(helpers.serverStatus(fakeHass({ "binary_sensor.p": "unavailable" }), server).key, "unreachable");
});

test("sensor status from the BMC's health and limits", () => {
  const limits = { entity_id: "sensor.t", upper_non_critical: 80, upper_critical: 90 };
  const at = (value, health = "ok") => fakeHass({ "sensor.t": { state: String(value), attributes: { health } } });
  assert.equal(helpers.sensorStatus(at(50), limits).label, "Normal");
  assert.equal(helpers.sensorStatus(at(85), limits).label, "Warning");
  assert.equal(helpers.sensorStatus(at(95), limits).label, "Critical");
  assert.equal(helpers.sensorStatus(at(50, "critical"), limits).label, "Critical");
  assert.equal(helpers.sensorStatus(fakeHass({}), limits).label, "No reading");
});

test("a lock-class state sensor is fine when unlocked", () => {
  const lock = (state) => fakeHass({ "binary_sensor.l": { state, attributes: { device_class: "lock" } } });
  assert.equal(helpers.discreteStatus(lock("on"), "binary_sensor.l").label, "Usable");
  assert.equal(helpers.discreteStatus(lock("off"), "binary_sensor.l").label, "Locked");
  assert.equal(helpers.discreteStatus(fakeHass({ "binary_sensor.x": "on" }), "binary_sensor.x").label, "Problem");
});

test("uptime only from an uptime entity", () => {
  const server = { entities: { uptime: "sensor.up" } };
  const minutes = fakeHass({ "sensor.up": { state: "90", attributes: { unit_of_measurement: "min" } } });
  assert.equal(helpers.uptimeSeconds(minutes, server), 5400);
  assert.equal(helpers.uptimeSeconds(fakeHass({}), { entities: {} }), null);
});

test("event log entries get a tone", () => {
  assert.equal(helpers.eventTone({ event: "Upper critical threshold" }).kind, "Critical");
  assert.equal(helpers.eventTone({ event: "Upper non-critical going high" }).kind, "Warning");
  assert.equal(helpers.eventTone({ event: "Power Supply AC lost", deasserted: true }).kind, "Cleared");
  assert.equal(helpers.eventTone({ event: "Something else" }).kind, "Sensor");
});

test("findSensor looks through every sensor list", () => {
  const server = { temperatures: [], fans: [{ entity_id: "sensor.f" }], voltages: [], power_readings: [] };
  assert.deepEqual(helpers.findSensor(server, "sensor.f"), { entity_id: "sensor.f" });
  assert.equal(helpers.findSensor(server, "sensor.none"), undefined);
});
