# Settings

Open them with **Settings → Devices & services → IPMI → ⚙ Configure** on a server's entry. Each server has its own
settings. Saving reloads that server's entities straight away.

| Option | Default | What it does |
|---|---|---|
| Update every | 30 seconds | How often Home Assistant reads the BMC (10 to 3600 seconds) |
| Show these | Every group except Fan control | Which groups of entities this server shows |
| Dashboard | Shown, with IPMI's own data | What the Home Lab dashboard shows for this server (the table under [Dashboard](#dashboard)) |

## Update every

How often Home Assistant reads the BMC, in seconds (10 to 3600, default 30). Each update reads every sensor, one
request per sensor, so a board with 40 sensors gets about 45 small requests. BMCs are slow computers: 30 seconds is
gentle on them. Power-on hours and the BMC's network settings are read every 10 minutes; the event log's entries are
only fetched when the log changes.

## Show these

The groups of entities this server shows. Powered on, Problem and Health are always there.

| Group | Shown by default | What's in it |
|---|---|---|
| Temperatures | Yes | Every temperature sensor |
| Fan speeds | Yes | Fan RPM sensors, and each fan header's duty on ASRock Rack boards |
| Voltages | Yes | Every voltage sensor |
| Power, current and PSU readings | Yes | PSU power, current and input voltage; Power consumption and Energy |
| Status sensors | Yes | The BMC's state sensors: PSU status, AC lost, intrusion, PROCHOT, THERMTRIP, and any other sensor that doesn't fit a group above |
| Chassis status | Yes | Chassis intrusion, cooling, drive and power faults, overload, interlock, front panel lockout |
| Event log | Yes | Last event, Last event time, Event log entries, the Event log entity, Clear event log |
| Power controls | Yes | Power switch; Power on, Shut down, Power off (force), Reset, Power cycle buttons |
| Advanced controls | Yes | Next boot device, After a power cut, Identify LED, Diagnostic interrupt, Restart BMC |
| BMC details | Yes | BMC firmware, BIOS version, BMC IP and MAC address, Power-on hours |
| Fan control | **No** | ASRock Rack only: Fan mode and a duty control per fan header |

Hiding a group removes its entities from Home Assistant (they don't stay behind as unavailable). Showing it again
brings them back with the same entity IDs, so their history and your automations still work.

A group only shows what the BMC has: a board without PSU sensors has nothing under Power readings, and the Fan
control group does nothing on other makes.

**Fan control** is off until you turn it on because in manual mode the BMC no longer speeds the fans up when the
server gets hot: your automation has to. Read [ASRock Rack](ASRock-Rack.md) first.

## Dashboard

What the [Home Lab dashboard](Dashboards-and-Automations.md) shows for this server (folded away under **Home Lab
dashboard**). The dashboard is a separate install; without it, only BMC web page does anything. All optional:
leave a field empty to use what IPMI reads itself.

| Option | Default | What it does |
|---|---|---|
| Show on the Home Lab dashboard | On | Untick to leave this server off the dashboard |
| Position | Empty | Where the server comes on the dashboard: 1 first, then 2 and so on; servers without one come after, by name |
| BMC web page | `https://` and the BMC's address | The address the dashboard's Console and Open KVM buttons open, and the device page's link (http:// or https://) |
| Web UI | Empty: no Web UI button | The server's own web interface, such as TrueNAS at `https://truenas-01.lan`: the dashboard shows a Web UI button next to Console |
| Power draw | IPMI's Power consumption | A power sensor (W) to use instead of IPMI's Power consumption, e.g. a smart plug's |
| Energy | IPMI's Energy | An energy sensor (kWh) for today's energy, instead of IPMI's Energy |
| Uptime | Empty: the dashboard shows — | A sensor with the operating system's uptime (a duration, or the time it booted); the BMC can't tell |
| Location | The device's area | Shown on the server's tab |
| Asset tag | The board's own asset tag | Shown on the server's tab |
| Picture | A server drawing | The server's picture, as a path Home Assistant serves, such as `/local/srv-01.png` (put the file in `/config/www/`). Pictures from other sites aren't accepted, so the dashboard never loads anything from the internet |

Like every setting here, saving reloads this server's entry; the dashboard picks the change up the next time it
opens.
