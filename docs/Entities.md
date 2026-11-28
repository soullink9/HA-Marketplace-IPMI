# Entities

Entity IDs start with the server's device name, for example `sensor.x570d4u_2l2t_192_168_1_20_cpu_temp`. Below,
`<server>` stands for that part.

## The BMC's own sensors

Every sensor in the BMC's sensor data records becomes an entity named as the BMC names it (`CPU Temp`, `FAN1`,
`12V`, `PSU1 POUT`...).

- **Numeric sensors** (temperatures, fans, voltages, currents, power) are sensors with Home Assistant's units and
  device classes, so they graph and convert like any other. Attributes: `sensor_type` (the IPMI type), `health`
  (ok, warning, critical, failed), `states` (thresholds crossed, e.g. "Upper critical threshold"), and the limits
  the BMC checks the sensor against, where it has them: `lower_non_recoverable`, `lower_critical`,
  `lower_non_critical`, `upper_non_critical`, `upper_critical`, `upper_non_recoverable` (read once per session).
- **State sensors** (PSU status, AC lost, ChassisIntr, CPU_PROCHOT, CPU_THERMTRIP...) are problem binary sensors:
  on when the BMC rates what the sensor asserts as a warning or worse. The `states` attribute says what it asserts
  ("Presence detected", "Power Supply AC lost"...).
- While the server is off, sensors that only work with it on (CPU, DIMMs, fans, most rails) are unavailable; the
  standby ones (board temperature, 3VSB, 5VSB, battery) keep reading.
- A sensor the BMC only lists later (some do once the server is on) is added when it first appears.

On the X570D4U-2L2T that means: MB Temp, Card Side Temp, CPU Temp, X570 Temp, the DDR4 temperatures, TR1; FAN1 to
FAN6 (FAN4 to FAN6 have two tachs, `_1` and `_2`); 3VSB, 5VSB, 3V, 5V, 12V, VCPU, VSOC, VCCM, APU_VDDP and the PM_
rails, BAT; and with a PSU on the PSU SMBus header, PSU1/PSU2 VIN, IOUT, PIN, POUT, Temp, Status and AC lost.

## Always shown

| Entity | What it is |
|---|---|
| `binary_sensor.<server>_powered_on` | The server's power. Attribute `last_power_event` (ac_failed, overload, interlock, fault, ipmi_command) |
| `binary_sensor.<server>_problem` | On when any sensor is at warning or worse. Attribute `problems` lists them |
| `sensor.<server>_health` | ok, warning, critical or failed: the worst of every sensor. Attribute `problems` |

## Chassis status

Problem binary sensors from the BMC's chassis status: **Chassis intrusion** (tamper), **Cooling fault**, **Drive
fault**, **Power fault**, **Power overload**, **Power interlock**, and **Front panel buttons** (a lock: "locked" when
the BMC has locked out the case's buttons).

## Power controls

| Entity | What it does |
|---|---|
| Power (switch) | On powers the server on. **Off asks the operating system to shut down** (like a short press of the power button), so it can take a minute |
| Power on | Powers on |
| Shut down | Asks the operating system to shut down (ACPI) |
| Power off (force) | Cuts the power at once, like holding the power button. Unsaved work is lost |
| Reset | Hard reset, like the reset button |
| Power cycle | Off, then on again after a few seconds. Only works while the server is on |

After a power command the states are read again at once and after 5 seconds.

## Advanced controls

| Entity | What it does |
|---|---|
| Next boot device | Boot once from BIOS boot order (no override), network (PXE), hard disk, CD/DVD, USB or BIOS setup. The BIOS clears it after that boot |
| After a power cut | Stay off, restore the previous state, or power on |
| Identify LED | The UID light, to find the server in a rack |
| Diagnostic interrupt (NMI) | Disabled by default. Makes most operating systems stop with a crash dump: for debugging a hung server |
| Restart BMC | Disabled by default. Restarts the BMC only; the server keeps running. The BMC is unreachable for a minute or two |

## Event log

| Entity | What it is |
|---|---|
| Last event | "CPU Temp: Upper critical threshold". Attributes: `sensor`, `sensor_type`, `event`, `details`, `severity`, `timestamp`, `record_id`, `deasserted` |
| Last event time | When it happened (by the BMC's clock) |
| Event log entries | How many entries the log holds. Attribute `free_bytes` |
| Event log (event entity) | Fires for each new entry; event type `ok`, `warning`, `critical` or `failed`, with the entry's fields |
| Clear event log | Empties the log |

Example: notify on any critical event.

```yaml
triggers:
  - trigger: state
    entity_id: event.x570d4u_2l2t_192_168_1_20_event_log
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type in ['critical', 'failed'] }}"
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.to_state.attributes.sensor }}: {{ trigger.to_state.attributes.event }}"
```

## BMC details

BMC firmware, BIOS version (when the BIOS gives it to the BMC), BMC IP address, BMC MAC address (disabled by
default), and Power-on hours.

## Power and energy

In the Power readings group:

- **Power consumption** (`sensor.<server>_power_consumption`, W): the server's draw. The BMC's DCMI power reading
  where it has one; otherwise the power supplies' input power added up (PSU1 PIN + PSU2 PIN...), or their output
  power if there's no input reading. The `source` attribute says which: `dcmi`, `psu_input` or `psu_output`. The
  X570D4U-2L2T has no DCMI reading, so with a PSU on its PSU SMBus header this is PSU1 PIN.
- **Energy** (`sensor.<server>_energy`, kWh, total increasing): Power consumption added up over time, ready for the
  Energy dashboard (as an individual device). Gaps of more than 15 minutes (Home Assistant stopped, the BMC
  unreachable) are skipped rather than guessed. It carries on from its last value after a restart.

Both only exist when the board gives a power reading.

## Fan control (ASRock Rack)

`sensor.<server>_fan1_duty` and so on show the duty each fan header runs at (Fan speeds group). With the Fan
control group on, **Fan mode** (Automatic or Manual) and **FAN1 duty control**... appear. See
[ASRock Rack](ASRock-Rack.md).
