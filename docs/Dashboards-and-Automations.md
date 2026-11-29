# Dashboards and Automations

IPMI comes with its own dashboard, and its entities work in any card and automation. This page covers both.

## The Home Lab dashboard

IPMI adds a **Home Lab** dashboard to the sidebar: every server at a glance, a page per server with its controls,
sensors and event log, and, when [TrueNAS Apps](https://github.com/soullink9/HA-Marketplace-TrueNAS-Apps) is set
up, your apps with their CPU, memory and network use, logs and updates.

![The Overview tab](images/dashboard-overview.png)

### Who sees it, and how it's made

- **Created for you.** The first time an administrator opens Home Assistant after IPMI is set up, the dashboard is
  added under **Settings → Dashboards** as *Home Lab*, in the sidebar. It is made once: if you delete it, it stays
  deleted. To get it back, **Settings → Dashboards → Add dashboard → Home Lab (IPMI)**.
- **Administrators only.** It has the power buttons, so only admin users see it (the dashboard's *Admin only*
  setting, which you can change), and the data behind it is only given to admins.
- **Always up to date.** It isn't a list of cards that goes stale: each time it opens it lays itself out from what
  exists now. A server you add gets its own tab; groups hidden in Configure, disabled entities and servers you
  take off the dashboard don't show. Entities you *hide* in Home Assistant still show here, so you can hide IPMI's
  and TrueNAS Apps' entities to keep them off Home Assistant's automatic dashboards and see them only on this one. To change it by hand, open it, **⋮ → Edit dashboard → Take control**; from then on it is an
  ordinary dashboard that no longer follows your servers.
- **Light and dark.** It uses your Home Assistant theme, so it follows the light/dark setting of your profile (by
  default, your device's).
- **Nothing from the internet.** The cards are IPMI's own, served by your Home Assistant from the integration's
  folder. They load nothing from other sites and send nothing anywhere. See [Privacy](Privacy.md) for the app icons.

### Overview

The number of servers and how many are on, the average system temperature, total power draw and average fan speed
(with how they changed over the last hour or since yesterday, once there is history). Then each server as a card or
a table row, with its power menu and a link to its BMC's web page (*Console*); power and temperature history for
all servers; the newest entries of every server's event log; and quick actions for a server you pick.

### A server's tab

![A server's tab](images/dashboard-server.png)

- **Header:** the server's picture, name, status, model, IP address, uptime, location and asset tag, and Power On,
  Power Off, Power Cycle, Graceful Shutdown and Open KVM (the BMC's web page, where the remote console is).
- **Overview:** system and CPU temperature against their limits, average fan speed, power draw and today's energy,
  the power state; 24-hour graphs of temperatures, fans and power; every sensor with its status; device information.
- **Hardware:** board, firmware and BMC details, chassis status, and the fan duty of each header (ASRock Rack).
- **Sensors:** every sensor by group, with the value and status (Normal, Warning or Critical, from the BMC's own
  limits and health).
- **Event Log:** the BMC's newest event log entries, and Clear event log.
- **Settings:** the server's controls (power switch, next boot device, after a power cut, identify LED, fan mode and
  duty when Fan control is shown) and a link to its Configure page.

Every button that turns a server off, resets it or power cycles it asks first.

### Applications

![The Applications tab](images/dashboard-applications.png)

Shown when TrueNAS Apps (1.5.0 or newer) is set up. Totals for your apps and TrueNAS, then every app with its status,
CPU, memory and network use, Start/Stop, its logs, and a ⋮ menu (restart, recreate, update, details). Up to 12 apps show at
once; with more, the rest scroll inside the Applications box, so the page stays even. Show them as cards or
as a list (the **View** switch; your browser remembers the choice, as it does for the Overview's Cards/Table). Pick a
category on the left (Media, Games, Productivity, Development, Home Automation, AI, Networking, Security, Storage,
Monitoring), filter by status, search and sort; see storage pools, the apps using the most CPU, memory or network, available updates (with
an Install button), TrueNAS's CPU, memory and network graphs, and recent app events. Each app's icon is the one
TrueNAS Apps' update entity shows.

The **TrueNAS** button at the top opens TrueNAS's web interface, at `https://` and the address TrueNAS Apps connects
to. To open it somewhere else (a name, another port, a reverse proxy), click the link button next to it and enter the
address; it's saved for every admin, and an empty address goes back to the default.

The categories are built in: IPMI knows the apps people commonly run on TrueNAS (Jellyfin, the *arr apps, Immich,
Nextcloud, Paperless, Home Assistant, Traefik, Vaultwarden and many more) and every app on the
[awesome-selfhosted](https://github.com/awesome-selfhosted/awesome-selfhosted) list, over 1,400 names, and files each
by its TrueNAS app name, so there's nothing to set up, even for an app you install later. The list's apps go in the
same categories, by the list's sections (chat, email, wikis and the like under Productivity). A few of its names are
everyday words, such as Docs or Drop, and are left out so they can't misfile an app of yours. An app named like a
known one, such as `paperless-ngx` or `jellyfin-2`, goes with it (for names of three letters or fewer, only the exact
name counts); any other app is under **Other**. Only categories that have an app are listed. To have an app added to a category,
[open an issue](https://github.com/soullink9/HA-Marketplace-IPMI/issues).

### What IPMI can't read: the dashboard settings

A BMC knows the hardware, not the operating system, so some of what the dashboard shows can come from elsewhere. Set
it per server under **Settings → Devices & services → IPMI → ⚙ Configure → Dashboard** (see [Settings](Settings.md)):

| Setting | Used for | When empty |
|---|---|---|
| Show on the Home Lab dashboard | Leaving a server off the dashboard | Shown |
| Position | The order of the servers (cards, table rows and tabs): 1 first, then 2... | After the numbered ones, by name |
| BMC web page | Where Console and Open KVM go (and the device page's link), e.g. `https://ipmi-srv-01.lan` | `https://` and the BMC's address |
| Web UI | A Web UI button next to Console (cards, table and the server's tab) for the server's own web interface, e.g. TrueNAS | No button |
| Power draw | The power figures and graphs | IPMI's Power consumption |
| Energy | Today's energy | IPMI's Energy |
| Uptime | Uptime (a duration, or a timestamp of the last boot) | Not shown (the BMC can't tell) |
| Location | The location chip | The device's area |
| Asset tag | The asset chip | The board's asset tag, if it has one |
| Picture | The server's picture: a path Home Assistant serves, such as `/local/srv-01.png` | A drawing of a rack server |

If something else already measures a server, such as a smart plug for its power or an agent on the operating
system for its uptime, pick that entity here.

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
