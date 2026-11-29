# How the Numbers Work

Almost everything IPMI shows comes straight from the BMC. This page says where each value comes from, and how the
few it works out itself are calculated.

## How often values are read

Every **Update every** seconds (30 by default, see [Settings](Settings.md)), Home Assistant logs in to the BMC once
and reads, in that one session:

- the chassis status (power state, faults, intrusion, identify LED, what happens after a power cut),
- a reading for every sensor in the BMC's sensor list (its "SDR"),
- the event log's summary, and its entries only when the log has changed,
- the next boot device, the DCMI power reading where the board has one, and on ASRock Rack boards each fan header's
  duty.

Power-on hours and the BMC's network settings change rarely, so they're read every 10 minutes. A BMC that answers
"not supported" to an optional read (DCMI, the boot device...) isn't asked again until Home Assistant restarts.

After a command (a power button, the identify LED, a fan setting), the BMC is read again straight away so the
entities show the result; after a power command once more 5 seconds later, because the power state takes a moment
to change.

## The BMC's own sensors

Temperatures, fan speeds, voltages, currents and power readings are the BMC's own values, in the unit the BMC gives
(°C, RPM, V, A, W). Home Assistant converts units for display if you've asked it to (for example °F). A sensor has
no reading while the BMC reports none: most CPU, memory and fan sensors only read while the server is on.

Each sensor's attributes carry what the BMC reports about it: its IPMI `sensor_type`, its `health` (ok, warning,
critical or failed), the `states` it asserts (such as "Upper critical going high" or "Presence detected"), and the
limits it is checked against (`upper_non_critical`, `upper_critical`, `lower_critical`...), where the BMC has them.

The BMC's state sensors (PSU status, AC lost, CPU PROCHOT...) become binary sensors that are **on when the BMC says
the sensor's health isn't OK**.

## Health and Problem

- **Health** is the worst health any of the BMC's sensors reports: ok, warning, critical or failed (in that order).
- **Problem** is on whenever Health isn't ok. Its `problems` attribute lists each sensor that isn't OK and what it
  reports, for example `PSU1 Status: Power Supply AC lost`.

Both come from the BMC's own judgement of each sensor; IPMI adds no limits of its own.

## Power consumption

The server's power draw in watts, from the first of these the board has:

1. The BMC's **DCMI power reading** (`source: dcmi`), the board's own measurement.
2. The power supplies' **input power** added up (`source: psu_input`): every watt sensor named like PIN, "input" or
   "in power".
3. The power supplies' **output power** added up (`source: psu_output`), when there's no input reading.

The X570D4U-2L2T has no DCMI reading, so with a power supply on its PSU SMBus header this is PSU1 PIN.

## Energy

Energy (kWh) adds Power consumption up over time: at each update it adds the average of the previous and current
watts times the time between them (the trapezoid rule). A gap longer than 15 minutes, while Home Assistant was
stopped or the BMC didn't answer, is left out rather than guessed. It carries on from its last value after a
restart, and never goes down, so Home Assistant's Energy dashboard can use it.

## Fan duty (ASRock Rack)

ASRock Rack BMCs report and take each fan header's duty as a raw number. IPMI shows it as a percentage:

- On the X570D4U-2L2T (BMC 1.x) the raw scale runs from 30 to 63. IPMI maps 30 to 20 % and 63 to 100 %, evenly in
  between. Other ASRock Rack boards use percentages directly.
- The BMC refuses duties below 20 %, so the duty controls start at 20 %.
- On the X570D4U-2L2T a change of more than 8 raw steps at once is refused, so a bigger change is sent as several
  steps.

[ASRock Rack](ASRock-Rack.md) has the details and their sources.

## Event log

The event log entities read the BMC's System Event Log. Each entry's severity (`ok`, `warning`, `critical` or
`failed`) is the health the BMC gives the event; times are the BMC's own clock. The Event log entity fires once for
each entry added since the previous update; entries already in the log when Home Assistant starts don't fire.

## Power-on hours

The BMC's power-on hours counter, converted to hours. It counts the hours the server has been on over its life, not
since the last boot.

## On the Home Lab dashboard

- **Uptime** needs an uptime sensor from the operating system (Configure → Dashboard → Uptime). The BMC can't tell
  when the operating system started, and the power state's last change resets when Home Assistant restarts, so
  without one the dashboard shows —.
- **Today's energy** is how much the Energy sensor (or the one you chose) went up since midnight, from Home
  Assistant's long-term statistics.
- **Fans** shows the average speed of the fans that are turning.
- A sensor's **Warning** or **Critical** label comes from the BMC's health for it, or from its limits when the value
  has crossed one.
