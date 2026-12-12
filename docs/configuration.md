# Configuration

The configuration is a single YAML file. The bundled [config/circadia.yaml](../config/circadia.yaml) uses made-up device addresses and light IDs, so make a copy and fill in your own. A minimal setup looks like this:

```yaml
timezone: Europe/Berlin

defaults:
  timeout: 120            # seconds until lights-out
  override_timeout: 1800  # seconds a set_override lasts, or a light chosen for an empty room
  daylight: 150           # lux at which the light no longer turns on

scenes:
  day: {brightness: 85, kelvin: 4500}      # brightness in percent
  evening: {brightness: 45, kelvin: 2700}

schedule:                 # local time, in quotes
  "06:30": day
  "18:30": evening

rooms:
  hallway:
    light: 00000000-0000-4000-8000-000000000001  # Hue light UUID
    timeout: 30           # rooms can override any of the defaults
    sensors:
      "0x0000000000000001": {role: motion}
```

A few things to know:

- Identify sensors by their IEEE address, in lowercase and in quotes. You can rename devices in Zigbee2MQTT without touching this file.
- `role` is `motion` or `presence`. Circadia reads the device's `occupancy` or `presence`, light level and battery using the properties Zigbee2MQTT exposes. This includes declared binary values such as `"ON"` and `"OFF"`.
- To select a specific payload key, set `field`, `lux_field` or `battery_field`. For example, `field: occupancy_left` selects that endpoint's motion reading. An unlisted activity key must carry a JSON boolean. Without a configured key or a matching activity reading, Circadia logs `sensor_without_capability`.
- Each sensor and each light can only belong to one room.

Check your file, then try it out. The global `--config` option goes before the command:

```sh
uv run circadia --config path/to/rooms.yaml check
uv run circadia --config path/to/rooms.yaml replay examples/hallway.jsonl
```

The example recording uses the hallway sensor address from the bundled configuration. Adapt it if you changed that address.

## Use an existing Hue scene

Put the Hue scene UUID in `hue_scene_id`. An external agent can edit this YAML directly. A room's `schedule` replaces the shared schedule for that room. Add the scene and room schedule to the existing sections as shown below.

```yaml
scenes:
  abendrot:
    hue_scene_id: 00000000-0000-4000-8000-000000000020  # replace with the scene UUID

rooms:
  study:
    schedule:
      "06:30": day
      "21:30": abendrot
      "23:00": night
```

Keep the room's sensor and light assignments in the same room entry. For multiple lights, supply their Hue light UUIDs as a `lights` list in place of `light`. The scene's targets must belong to that room.

While `circadia run` is active, it checks the file about once a second. Changes to scenes and schedules are validated together and take effect on the next automatic decision. A manual selection has priority. The service logs `config_reloaded` on success or `config_reload_rejected` when it keeps the last valid plan. Changes to room devices, timeouts, thresholds or timezone require a restart.

Publish updates by replacing the file atomically where possible. If Docker bind-mounts the configuration as an individual file, mount its directory for atomic replacement to be visible inside the container.
