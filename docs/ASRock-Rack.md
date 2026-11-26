# ASRock Rack boards

ASRock Rack's AMD and Intel boards (X570D4U, X570D4U-2L2T, X470D4U, ROMED8-2T and others) use an AMI MegaRAC BMC on
an ASPEED AST2500. Everything standard works as on any board; on top, the integration uses ASRock's own commands
for the fans.

## What the X570D4U-2L2T's BMC offers, and what the integration uses

| BMC feature | In Home Assistant |
|---|---|
| Sensors: temperatures, FAN1-FAN6 (two tachs on FAN4-FAN6), voltage rails, PSU (PMBus) readings and status, chassis intrusion, CPU PROCHOT/THERMTRIP | One entity each (see [Entities](Entities.md)) |
| Power on/off, soft shutdown, reset, power cycle, NMI | Power switch and buttons |
| Power restore policy, boot device override, identify (UID) LED | Advanced controls |
| System event log | Event log entities, Clear event log |
| BMC firmware, BIOS version, BMC network settings, power-on hours | BMC details |
| Fan control (web page: Settings → Fan Control) | Fan duty sensors; Fan mode and duty controls (Fan control group) |
| Restart BMC | Button (disabled by default) |
| Remote KVM, virtual media, BIOS/BMC firmware update, user and network settings, Redfish | Not in Home Assistant: use the BMC's web page (the device page links to it) |

The X570D4U-2L2T has no DCMI power measurement; with a PSU connected to the PSU SMBus header, its PSU1 PIN sensor
is the server's power draw.

## Fan control

ASRock doesn't publish its fan commands. These come from owners of the boards who worked them out, and were
checked against the X570D4U on BMC 1.35:
[asrockrack-ipmi-fan-control](https://github.com/stblassitude/asrockrack-ipmi-fan-control) (X570D4U, BMC 1.35) and
[ipmitool-asrock-fan-control](https://github.com/andyattebery/ipmitool-asrock-fan-control) (other AST2500 boards).

| Command (network function 0x3A) | What it does |
|---|---|
| `0xDA` | Read the duty each of 16 fan slots runs at now |
| `0xD8` + 16 bytes | Set each slot's mode: 0 automatic (the BMC's curve), 1 manual |
| `0xD6` + 16 bytes | Set each slot's manual duty |
| `0xD9` | Read each slot's mode (not on every firmware; the X570D4U on 1.35 may not have it) |

Slot 1 is header FAN1, slot 2 FAN2, and so on; the integration only offers headers that have a fan sensor.

How the integration uses them:

- **Fan mode: Manual** switches every fan to manual, holding each at the speed it was running at, so nothing
  changes until you set a duty. **Automatic** hands every fan back to the BMC.
- **FANn duty control** (20-100 %) sets one header, switching to manual first if needed. The others keep their
  speed.
- The BMC refuses less than 20 %, so a fan can't be stopped this way.
- **Duty scale.** On X570D4U-family boards with BMC 1.x the duty byte runs from 30 (20 %) to 63 (100 %), and the BMC
  rejects a change of more than 8 in one write, so the integration makes a big change in several steps a quarter
  of a second apart. Other ASRock Rack boards use the percentage itself. The integration picks the scale from the
  board's name and firmware, and switches to percentages for good if the BMC ever reports a duty above 63.
- If the BMC can't report the mode, Fan mode shows unknown until you set it from Home Assistant.

**In manual mode the BMC no longer speeds the fans up when the server gets hot.** If you use it, write an
automation that raises the duty with the CPU temperature, or switch back to Automatic when it gets warm. For
example:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.x570d4u_2l2t_192_168_1_20_cpu_temp
    above: 75
actions:
  - action: select.select_option
    target:
      entity_id: select.x570d4u_2l2t_192_168_1_20_fan_mode
    data:
      option: auto
```

**Check before you rely on it.** Owners report different scales on different firmware (ASRock support hands out
newer BMC firmware, 3.x, that may behave differently). After turning fan control on, set one fan to 100 % and check
its RPM rises, then to 50 % and check it falls. Download diagnostics shows the scale in use (`fan_scale`). If it's
wrong, set Fan mode back to Automatic and [open an issue](https://github.com/soullink9/HA-Marketplace-IPMI/issues)
with your board, BMC firmware and the output of `ipmitool -I lanplus -H <bmc> -U <user> -P <password> raw 0x3a 0xda`.

The BMC's web page can set fan curves of its own (Settings → Fan Control); those apply in Automatic mode.
