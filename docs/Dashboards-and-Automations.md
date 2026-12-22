# Dashboards and Automations

IPMI's entities work in any card and automation, and there's a ready-made dashboard if you'd rather not build one.

## The Home Lab dashboard

**[IPMI Dashboard](https://github.com/soullink9/HA-Marketplace-IPMI-Dashboard)** is a separate, optional install: every
server at a glance, a page per server with its controls, sensors and event log, and your apps when
[TrueNAS Apps](https://github.com/soullink9/HA-Marketplace-TrueNAS-Apps) is set up. Its
[Installation](https://github.com/soullink9/HA-Marketplace-IPMI-Dashboard/blob/main/docs/Installation.md) page
has the steps, and [Dashboard](https://github.com/soullink9/HA-Marketplace-IPMI-Dashboard/blob/main/docs/Dashboard.md)
shows every tab.

IPMI's part is the data behind it. A BMC knows the hardware, not the operating system, so you can set per server where
the dashboard takes what IPMI can't read, such as uptime: **Settings → Devices & services → IPMI → ⚙ Configure →
Home Lab dashboard** (see [Settings](Settings.md#dashboard)). Without the dashboard, that data is never asked for.

**Coming from 2026.12.21 or earlier**, when the dashboard was built in: install IPMI Dashboard first, then update IPMI,
restart and reload your browser. The Home Lab dashboard you have carries on as it is. If it shows "Timeout waiting for
strategy element", IPMI Dashboard isn't installed yet. If you don't want it any more, delete it under **Settings →
Dashboards**.

## Automations

The entity IDs below are for a server added as **X570D4U-2L2T (192.168.1.20)**; yours start with your server's
device name. Each goes in **Settings → Automations & scenes → Create automation → ⋮ → Edit in YAML**.

### Notify on a critical event in the event log

The Event log entity fires for each new entry in the BMC's event log, with its severity as the event type.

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

### Notify when a server has a problem

Problem turns on when any of the BMC's sensors reports a health other than OK; its `problems` attribute lists
which, and what each reports.

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.x570d4u_2l2t_192_168_1_20_problem
    to: "on"
    for: "00:02:00"
actions:
  - action: notify.notify
    data:
      message: "Server problem: {{ state_attr(trigger.entity_id, 'problems') | join(', ') }}"
```

### Shut a server down when the CPU runs hot

Shut down asks the operating system to shut down cleanly (like a short press of the power button).

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.x570d4u_2l2t_192_168_1_20_cpu_temp
    above: 90
    for: "00:01:00"
actions:
  - action: button.press
    target:
      entity_id: button.x570d4u_2l2t_192_168_1_20_shut_down
```

Try it once by hand first: [Troubleshooting](Troubleshooting.md) explains what the operating system needs for
Shut down to work.
