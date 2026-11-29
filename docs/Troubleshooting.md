# Troubleshooting

**"No answer from the BMC"** when adding a server
- Use the BMC's address, not the server's operating system's. Check it opens the BMC's web page.
- Check IPMI over LAN is on (ASRock Rack: BMC web page → Settings → Services; or the BIOS's Server Mgmt page).
- Home Assistant must reach UDP port 623 on the BMC: check firewalls and VLANs between them.
- Test from another machine: `ipmitool -I lanplus -H <bmc> -U <user> -P <password> chassis status`.

**"The BMC turned down the user name or password"**
- Check the user exists on the BMC and is allowed IPMI (on some BMCs, "IPMI messaging" or "LAN" access per user).
- BMCs limit user names to 16 characters and passwords to 16 or 20.
- A BMC with a Kg key (BMC key) set isn't supported yet.

**Everything goes unavailable now and then**
- BMCs can be slow and occasionally miss a reply; Home Assistant retries at the next update. Raise **Update every**
  in [Settings](Settings.md) if it happens often.
- A BMC allows only a few sessions at once. Close stale web or KVM sessions, and don't add the same BMC twice.

**Many sensors are unavailable** while the server is off: that's normal, they only read with the server on.

**An entity I just enabled shows Unknown**: Home Assistant reloads the integration about 30 seconds after you enable
an entity; it reads normally after that. That's how Home Assistant works, not a fault.

**A value looks wrong**: first check it against the BMC's own web page (most values come straight from it, see
[How the Numbers Work](How-the-Numbers-Work.md)), and whether Home Assistant is converting the unit (°F, for
example).

**A power command does nothing**
- Operator or Administrator rights are needed; a User can only read.
- Shut down (and the Power switch's off) asks the operating system: it needs ACPI power button handling (on Linux,
  `systemd-logind` handles it; on a minimal install, `acpid`).
- Power cycle only works while the server is on.

**Fan control**: see [ASRock Rack](ASRock-Rack.md#fan-control).

**Logs**: Settings → System → Logs, search for `ipmi`. For more detail, add to `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.ipmi: debug
```

When reporting a problem, attach **Download diagnostics** from the server's device page (⋮ menu). It leaves out the
login, addresses and serial numbers.
