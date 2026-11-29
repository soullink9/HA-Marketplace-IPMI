# Settings

Open them with **Settings → Devices & services → IPMI → ⚙ Configure** on a server's entry. Each server has its own
settings. Saving reloads that server's entities straight away.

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

What the [Home Lab dashboard](Dashboard.md) shows for this server (folded away under **Dashboard**). All optional:
leave a field empty to use what IPMI reads itself.

| Setting | What it does |
|---|---|
| Show on the Home Lab dashboard | Untick to leave this server off the dashboard |
| Position | Where the server comes on the dashboard: 1 first, then 2 and so on; servers without one come after, by name |
| BMC web page | The address the dashboard's Console and Open KVM buttons open, and the device page's link (http:// or https://); `https://` and the BMC's address when empty |
| Web UI | The server's own web interface, such as TrueNAS at `https://truenas-01.lan`: the dashboard shows a Web UI button next to Console. No button when empty |
| Power draw | A power sensor (W) to use instead of IPMI's Power consumption, e.g. a smart plug's |
| Energy | An energy sensor (kWh) for today's energy, instead of IPMI's Energy |
| Uptime | A sensor with the operating system's uptime (a duration, or the time it booted); the BMC can't tell |
| Location | Shown on the server's tab; the device's area when empty |
| Asset tag | Shown on the server's tab; the board's own asset tag when empty |
| Picture | The server's picture, as a path Home Assistant serves, such as `/local/srv-01.png` (put the file in `/config/www/`). Pictures from other sites aren't accepted, so the dashboard never loads anything from the internet |

Like every setting here, saving reloads this server's entry; the dashboard picks the change up the next time it
opens.
