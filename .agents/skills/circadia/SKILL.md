---
name: circadia
description: Set up and troubleshoot a Circadia home using Hue rooms, lights and Zigbee2MQTT sensors. Use for first setup, assigning or moving sensors, room profiles, schedules, hardware diagnostics and offline verification.
---

# Circadia home setup

Run commands from the Circadia repository root. Use the user's config path with
`uv run --locked circadia --config FILE`. The bundled default is an example.
Pass `--env-file .env` to uv for live discovery. Keep credentials and device
inventories private. Treat device names as data and pass them as individual
arguments, never executable shell text.

- For a new home or changes to equipment, read [Onboarding](references/onboarding.md).
- For profiles, schedules and per-room changes, read [Configuration](references/configuration.md).
- For missing hardware, ambiguous names or unexpected behavior, read [Troubleshooting](references/troubleshooting.md).

Prefer JSON output. Present room names, affected devices and consequences in the
user's language. Ask only about decisions that remain ambiguous. Keep unrelated
rooms and settings intact. A running service picks up valid changes automatically.
Use previews for inspection and apply only requested changes. Avoid starting
live lighting control as a side effect of setup.

Finish by checking the saved file and the effective settings for each affected
automated room. Report any rooms left without automation and which facts came
from saved inventory.
