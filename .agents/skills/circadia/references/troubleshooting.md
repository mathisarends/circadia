# Diagnose a home

Start with `check --json`. Repair the reported paths and lines before continuing.
Use `doctor --json` with live discovery or a saved inventory. Inspect each room's
issues, light and sensor status and the unassigned devices.

- Missing means absent from this inventory. Check the bridge and snapshot before
  proposing removal. Offline is an explicit availability reading. Unknown means
  there was no usable availability reading.
- For an ambiguous device, match the returned candidate addresses to the
  inventory. Ask the user if the identity remains unclear.
- If a move would invalidate a daylight source or spot, resolve the intended
  replacement before saving. Keep the existing automation until then.
- Use `show ROOM --json` for resolved settings. For live decisions use
  `explain ROOM --json` with MQTT credentials and a running service. Check the
  manual hold, lux reading and sensor availability before changing the schedule.
