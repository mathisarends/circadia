# Configuration

## Generate your first plan

Start with sensors already paired to Zigbee2MQTT and lights grouped into rooms
on the Hue Bridge. Copy [the environment template](../.env.example) to `.env`
and set `MQTT_USERNAME`, `MQTT_PASSWORD`, `HUE_BRIDGE_IP` and `HUE_APP_KEY`.
Set `MQTT_HOST` and `MQTT_PORT` for a remote broker. If you need a Hue key,
run `uv run python -c "from hueify.onboarding import setup; setup()"` in a
private terminal and follow the link-button prompt. Keep the printed values
out of logs and version control. Check the [MQTT permissions](mqtt.md) for
discovery and room state.

```sh
uv run --env-file .env circadia init --interactive --output local/rooms.yaml
uv run circadia --config local/rooms.yaml check
uv run circadia --config local/rooms.yaml plan wohnzimmer
uv run --env-file .env circadia --config local/rooms.yaml run --simulate-lights
```

Use the room aliases from your plan. Omitting `--output` prints YAML for review.
An existing file is never overwritten. The default timezone is `Europe/Berlin`.
Use `--timezone Europe/Vienna --location 48.21 16.37` for a different home with
an evening phase at local sunset. Without coordinates, evening starts at 18:30.
Day starts at 06:30 and night at 23:00. Adjust these starting values to taste.

- A sensor named `Wohnzimmer/Sofa` or `Wohnzimmer Sofa` matches the Hue room
  `Wohnzimmer`. Names must match unambiguously. In interactive mode press Enter
  to accept, type another room number or alias, or enter `-` to skip.
  Agents can repeat `--assign 0x0000000000000002=wohnzimmer` with different addresses.
- The importer uses `presence` for ongoing presence and `occupancy` for motion.
  Check these choices for your hardware. It prefers a dedicated illuminance sensor
  over one built into a detector. Review the warnings for unmatched sensors and
  skipped rooms. A usable room needs a detector and a complete set of dimmable lights.
- Lamps without color temperature get brightness-only presets. Compatible Hue
  scenes appear in the scene catalog. To use one, change the room's phase mapping,
  for example `evening: wohnzimmer_abendrot`. The importer leaves the starter
  presets active until you select a scene.
- Check the simulated commands before starting the service without
  `--simulate-lights`. For Compose, set `CIRCADIA_CONFIG=./local/rooms.yaml`.

For offline editing, save the UTF-8 output of `circadia discover --hue --json`
privately or use [the sample inventory](../examples/inventory.json). The following
walkthrough needs neither credentials nor a running service.

```sh
uv run circadia init --inventory examples/inventory.json --output local/demo.yaml
uv run circadia --config local/demo.yaml calibrate wohnzimmer --lux 48 52 50 --apply
uv run circadia --config local/demo.yaml simulate wohnzimmer --motion --at 20:30 --lux 50
uv run circadia --config local/demo.yaml simulate wohnzimmer --motion --at 20:30 --lux 60
```

## Calibrate daylight

Pick a moment when you'd want light on entry, usually at dusk. Leave the lamps
off. With Circadia running, use a second terminal and the same room file.

```sh
uv run --env-file .env circadia --config local/rooms.yaml calibrate wohnzimmer
uv run --env-file .env circadia --config local/rooms.yaml calibrate wohnzimmer --samples 3 --timeout 180 --apply
```

The first command previews a single reading. The second takes a new measurement
and saves it. Choose a sample count and timeout in seconds that fit your sensor's
reporting interval. Use `--json` on either command for structured output.
The sensor must report while the lights are off. In simulated mode, make sure
the physical lamps are also off. A newly started service may still have unknown
light state. Let one visit and its fade-out finish, then wait for a fresh lux
report. Check `explain` for the source, age and light state.

The measurement uses distinct `ambient_at` timestamps from a single online sensor
and the room's `max_age`. It ignores raw lux from illuminated visits and refuses
to calibrate during a fade or with unknown lamp state. The default timeout is
60 seconds. Alternatively, pass one or more measured values in lux with `--lux`
to bypass MQTT. You are responsible for the source and age of offline readings.

Circadia chooses the first integer above the median because the entry comparison
is strict. It estimates hysteresis as the largest of 1 lx, 10% of the median and
three median absolute deviations, rounded up. A zero median or deviation above
25% of the median calls for a new measurement. These are starting heuristics.
For 48, 52 and 50 lx, entry triggers below 51 lx. Once dark, the room counts as
bright again at 57 lx. This does not turn off the lamps during an occupied visit.

Only `--apply` edits the room file. It preserves inherited settings with a local
override, validates the result and refuses to publish a change that would affect
other settings. It checks for concurrent edits before replacing the file atomically.
The service picks up the new rule on its next automatic decision. A Compose
deployment with a single-file bind mount needs a container recreation to see the
replacement. Keep a backup of your room file.

## Learn from visits

Collection is off by default. To enable it, add `--learn ROOM` to the live
service command once for each room to study. Use your own device IDs and
credentials. This command controls physical lights.

```sh
uv run --env-file .env circadia --config local/rooms.yaml run --learn wohnzimmer
```

In another terminal, inspect the sample counts, uncertainty, reasons for
abstaining and the proposed YAML changes. Only `--apply` writes the plan.
It recomputes the estimate from the visits available at that moment and
uses the same validation, concurrent-edit check and atomic replacement as
one-time calibration. Keep a backup. A reset deletes observations for the
named room and leaves the plan intact.

```sh
uv run circadia --config local/rooms.yaml learn wohnzimmer
uv run circadia --config local/rooms.yaml learn wohnzimmer --json
uv run circadia --config local/rooms.yaml learn wohnzimmer --apply
uv run circadia --config local/rooms.yaml learn wohnzimmer --reset
```

Each completed visit contributes at most one row in `local/learning/visits.sqlite3`.
Use the same `--history-dir` on both commands. For a read-only container,
mount a private writable directory there. Use a separate directory for each
home. The database holds room names, calendar days, a hardware fingerprint,
entry lux, light use, a quality label and summary measurements. It omits
raw device IDs, messages and exact visit times. Keep it private. Each room
retains at most 256 records. Startup, writes and reviews purge rows aged
365 days or more. A change of sensors or lamps starts a separate sample set.
Remove `--learn` to stop recording before a final reset. Simulated lights
and replays cannot populate the live database. The usual service journal
and its retention policy are separate.

- **Daylight.** At least six lit and six unlit entries are needed. A fresh
  reading must come from a confirmed dark room or the independent sensor.
  An explicit MQTT off or scene request reversing the entry decision within
  30 seconds counts as a choice for daylight only. Other manual visits, fades,
  active modes and equipment outages are excluded. Mixing readings from
  different sensors blocks the daylight estimate. The current automation
  influences the observed split. Review the result against your experience.
- **Uncertainty.** The three brightest lit entries and three darkest unlit
  entries define the boundary. The estimate uses the midpoint of their
  medians. Uncertainty includes half the gap and the spread toward each
  extreme. Overlap or uncertainty above 25% of the midpoint blocks the edit.
  The hysteresis covers at least 10% of the midpoint and the uncertainty.
- **Lamp contribution.** The first same-sensor reading after the entry fade
  and a three-second settling period gives a lux difference within the first
  minute. Daylight can change too. This diagnostic never drives adaptation.
- **Vacancy.** The longest gap followed by renewed motion or presence in
  each visit helps estimate the countdown. At least six visits with gaps
  are required. High median absolute deviation or an outlying long gap
  blocks the estimate. A margin is added to the longest gap, with a minimum
  countdown of 15 seconds. Activity within 30 seconds after the countdown ran
  out suggests someone was still there. It extends the gap of the visit that
  just ended, so repeated early switch-offs lengthen the countdown and
  an isolated outlier blocks the estimate. Longer absences count as new visits.
  Visit length excludes the final countdown.

## Write a plan by hand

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
- `role` is `motion`, `presence` or `daylight`. Circadia reads the device's `occupancy` or `presence`, light level and battery using the properties Zigbee2MQTT exposes. This includes declared binary values such as `"ON"` and `"OFF"`.
- To select a specific payload key, set `field`, `lux_field` or `battery_field`. For example, `field: occupancy_left` selects that endpoint's motion reading. An unlisted activity key must carry a JSON boolean. Without a configured key or a matching activity reading, Circadia logs `sensor_without_capability`.
- Each sensor and each light can only belong to one room.

Check your file, then try it out. The global `--config` option goes before the command:

```sh
uv run circadia --config path/to/rooms.yaml check
uv run circadia --config path/to/rooms.yaml replay examples/hallway.jsonl
```

The example recording uses the hallway sensor address from the bundled configuration. Adapt it if you changed that address.

## Configure the atmosphere

[The full ambient example](../config/ambient.yaml) uses the following sections. Both examples use placeholder IDs. Change the coordinates to your own location for solar times.

- `devices` maps short names to a quoted IEEE address and optional `field`, `lux_field` or `battery_field`. Use the names in room `motion` and `presence` lists. A dedicated lux sensor can appear only in `daylight.sensor`. Each room needs at least one motion or presence sensor.
- `lights` maps short names to Hue light UUIDs. Put the names under the room's `light` or `lights`. Direct UUIDs and the original `sensors` mapping still work.
- `phases` maps names to local wall times, `sunrise` or `sunset`. Solar times are calculated for each local date using `location.latitude`, `location.longitude` and `timezone`. Include a fixed start so days without a solar event have a fallback.
- `rooms.<room>.scenes` chooses a scene for each phase. An omitted phase uses the scene with the same name. The shared `schedule` adds or overrides fixed times, followed by the room's `schedule`. The last applicable scene carries across midnight.
- `modes` maps a room mode to a scene. A client can send a [mode intent](mqtt.md) from a media player, workstation or bedtime routine. A manual choice wins. Otherwise an occupied room with a mode uses that scene even in daylight. Clearing the mode restores the time-based plan. Mode names have no built-in sensors or integrations.
- Scene values may be shared brightness and Kelvin, a native Hue scene, or a mapping of every light in a room to its settings. Each lit lamp takes brightness in percent and optionally Kelvin or a quoted hex color. Use `{power: false}` to keep a lamp off. Name every target once to avoid leaving a lamp in the previous scene.
- `transitions` accepts `enter`, `phase_change` and `leave`. Room settings inherit unspecified defaults. These are fade durations, so an entrance command is sent immediately. The bridge performs the fade. A fresh entry can interrupt a fade-out. Durations default to zero.
- Use numeric seconds or a string such as `200ms`, `8s`, `2m` or `1h`. A room's `vacant_after` is an alternative spelling of `timeout`. The vacancy countdown begins after the last motion in a motion-only room, or once all configured presence sensors have reported clear. A positive report cancels a pending switch-off.
- `manual_override` defaults to `until_vacant`. A duration like `30m` also limits the choice while occupied. A separate `override_timeout` controls the MQTT pause and the minimum grace period for a light chosen in an empty room. Use `clear_override` to resume early.

### External modes

The [studio plan](../config/adaptive.yaml) maps states from a player, a
computer and a bedtime routine to room modes. Send a [context intent](mqtt.md)
on each change and repeat the active state before its `ttl` expires.

```yaml
modes: {movie: cinema, work: day, sleep: night}
contexts:
  tv: {states: {playing: movie, paused: null, stopped: null}, priority: 20, debounce: 3s, ttl: 30s}
  computer: {states: {active: work, locked: null}, priority: 10, ttl: 2m}
  bedtime: {states: {asleep: sleep, awake: null}, priority: 30, ttl: 8h}
```

A state must last through `debounce` (default zero) before it takes effect.
Repeated reports renew the TTL without restarting the debounce period.
A null mapping releases the source after the same delay. The highest active
priority wins, with the alphabetically first source breaking ties. A lower
priority source can resume while its signal is still valid. The TTL starts
at receipt and must exceed the debounce period.

An explicit mode supersedes external signals. Manual room or lamp choices
still take precedence. External modes never supply occupancy. Confirmed
vacancy, restart or changing the context bindings clears external signals.
Use `explain` to see the winning source and deadline.

### Adjust light during a visit

Use this only with a sensor whose reading is independent of the room's
lights. Check that switching the lamps on and off leaves its reading steady.
The [studio example](../config/adaptive.yaml) uses the same named sensor for
the entry threshold and for continuous control.

```yaml
daylight: {sensor: window, below_lux: 150, max_age: 45s}
adaptive:
  independent_sensor: window
  target_lux: 200
  brightness: [25, 85]
  kelvin: [3000, 4500]
  interval: 10s
  hysteresis_lux: 5
  phases:
    evening: {brightness: [10, 55], kelvin: [2200, 3000]}
```

At zero daylight, lit lamps use the high brightness and warm white bounds.
At `target_lux` or above they reach the low brightness and cool white bounds.
Between them the targets vary linearly. The reference measures daylight
at the sensor. Each phase can set its own
bounds. Kelvin only applies to lamps with a Kelvin setting. Color coordinates,
off lamps, native Hue scenes, mode scenes, zone recipes and manual choices
keep their existing behavior. When a Hue inventory is available, Circadia
respects each lamp's reported minimum dim level and white temperature range.

The controller smooths observations exponentially over `interval` (default 10
seconds, minimum two). It keeps approaching the last reading until that
reading exceeds `max_age`, so a sensor may go quiet once its value settles.
Choose a `max_age` longer than the sensor's reporting interval. Changes
smaller than `hysteresis_lux` (default 5 lx) accumulate before moving the
target. During a phase, updates are limited to five brightness points and 150
K per interval. They fade over up to five seconds. Phase changes respect the
new bounds and fade over at least five seconds. On stale or missing data the
controller holds the last confirmed levels within those bounds. A new visit
without a fresh reading starts at the warm, bright end. Reloaded settings
continue from the confirmed levels. Increasing daylight never switches a lamp
off.

### Room zones

Use zones if different lamps in one room should follow different detectors.
Keep the detectors and lights assigned to the room. Add this section under
`rooms.wohnzimmer` in the [complete example](../config/zones.yaml).

```yaml
zones:
  sofa:
    sensors: [sofa]
    lights: [stehlampe, decke]
    rules:
      lesen: {after: 10s, phases: [evening], priority: 10, scene: leselicht}
  tisch:
    sensors: [esstisch]
    lights: [pendel, decke]
    rules:
      essen: {priority: 20, scene: tischlicht}
```

The room's normal occupancy and daylight checks still govern entry. Any
active detector in a zone starts its timer. Repeated reports preserve the
start time while the zone remains occupied. A motion detector counts until
it reports clear or the room's vacancy interval passes since its last motion.
For someone sitting still, use a presence sensor. The last person leaving
starts the usual room countdown without flashing back to the baseline.

Each named rule selects a scene after continuous occupancy for `after`
(default zero). Omit `phases` for all times. Phase filters follow the
shared named phases, including solar times, even when a room overrides its
schedule. A zone can use a shared brightness and Kelvin preset or a recipe
covering its lights. Extra lights in that room's recipe stay untouched by
the rule. Native Hue scenes are supported at room level. They must include
the zone lights so each lamp can return to its baseline. Circadia verifies
these targets against Hue when it reads the scene.

For each lamp, Circadia uses the first applicable choice below.

1. A manual room choice or an individual lamp adjustment.
2. The selected room mode.
3. The active zone rule with the highest integer `priority` (default zero).
4. The room's scheduled scene.

In the example, `tisch.essen` wins the shared ceiling lamp until the table
clears. Then `sofa.lesen` takes it back if someone is still reading. Zone
changes use the short `enter` transition and update only affected lamps.
Use `explain` to see which rule controls each lamp.

Run `circadia --config config/zones.yaml check` before using a new plan.
The editor schema describes the fields and priority rule. The command also
checks room membership, scene coverage and references. Rules sharing a
lamp and overlapping phases must have different priorities, even with
different dwell times. A longer stay can satisfy both timers.

### Manual control and wall switches

A **phase** is a time of day. A **scene** describes the lights a room uses in
that phase. A **transition** is the time the lamps take to reach the new state.
For example, the evening phase can begin at sunset and select a warm living
room scene. If you are already in the room, `phase_change: 15m` blends into
that scene over 15 minutes. A new arrival uses the short `enter` transition.

The default is `manual_override: until_vacant`. Turn up the reading lamp in
Hue and only that lamp keeps your choice. The other lamps follow phase and
mode changes. A timed override counts separately from each lamp's last change.
For a native Hue scene that would touch a protected lamp, Circadia sends the
eligible light actions individually. Bridge-only scene effects may differ.

Hue can report a group change as several individual updates. Circadia protects
each reported lamp, without guessing whether they came from one gesture. A
confirmed all-off, an unscoped adjustment, a single-lamp room or an explicit
MQTT scene or off request applies to the whole room. These choices replace
individual holds and take priority over automatic changes. Adjusting a lamp
during a deliberate room choice keeps room control manual. Send
`{"action":"clear_override"}` to the [room intent topic](mqtt.md) to release
all choices early. Use `explain` to inspect the lamps and release conditions.

With `vacant_after: 5m`, all presence sensors must report clear and the room
must remain empty for five minutes. Returning during those five minutes keeps
the override. With motion detectors alone, the timer runs from the last
motion. Once the visit ends, the next entry uses the current mode or phase
and the daylight rule. A room-specific `manual_override: 30m` would also
expire the choice after 30 minutes while occupied, including a manual off.
Keep `until_vacant` for rooms where an off choice must last the whole visit.

A conventional wall switch can remove power. Circadia cannot reach an
unpowered bulb. It tracks Zigbee connectivity through the Hue Bridge and
checks the inventory when the Hue event stream reconnects. After a reported
loss and return it waits one second for startup reports from the returning
bulbs before checking the room on the next tick.

- A normally automated occupied room gets the current scene when light is
  needed. A confirmed empty room goes dark. Unknown occupancy alone cannot
  trigger an automatic scene.
- A manual off stays off. A requested scene can be recalled. For an app
  adjustment, returning bulbs can recover their last known power, brightness
  and white temperature or color. Dynamic effects are outside this snapshot.
- A power cut shorter than Hue's detection interval may go unnoticed.
  Radio dropouts can look like power cuts. The bridge and bulb firmware
  determine the startup light before Circadia receives the recovery event.
  Manual choices and lamp snapshots live in memory and reset on service restart.

During a fade, Circadia compares Hue updates with the target and the expected
progress from the last known setting. Switching a lamp the other way or dimming
outside the expected range counts as a manual change. A manual adjustment close
to the expected progress can look identical to a bridge update.

### Daylight and failures

A numeric `daylight` is the entry threshold in lux. For more control, use a mapping:

```yaml
daylight:
  sensor: fenster
  below_lux: 100
  max_age: 5m
  hysteresis_lux: 15
```

With this rule, a reading below 100 lx counts as dark. Once dark, the sensor must reach 115 lx to count as bright. A mapping defaults to 10 lx of hysteresis. A numeric threshold uses zero hysteresis. Both default to a five-minute maximum age. Without a selected sensor, eligible room sensors supply the light level.

Readings while the lamps are lit or fading out remain visible as raw telemetry. They never block a later entrance. If the daylight reading is missing or too old, the room favors providing light. Increasing daylight alone never turns off an occupied room. Fresh activity and lux can be delivered separately. Invalid fields are logged independently.

Set `advanced.last_seen: ISO_8601` in Zigbee2MQTT to identify delayed reports.
Without a source timestamp, z2mify uses the arrival time. Circadia ignores motion
and presence readings older than the last accepted activity from that detector.
It still processes lux and battery independently. When several sensors supply
daylight readings, the newest eligible reading controls the room.

Use the supplied Zigbee2MQTT settings with `advanced.cache_state: false` and `cache_state_send_on_startup: false`. A full cached payload can repeat old movement as if it were new. Retained sensor reports are ignored. When availability is disabled a live reading provides evidence that its sender is online. An explicit offline state wins. An unavailable presence detector can keep lights on until fresh vacancy reports arrive.

### Inspect and edit

```sh
uv run --env-file .env circadia discover --hue --json
uv run circadia --config config/ambient.yaml plan wohnzimmer --date 2026-12-12 --json
uv run circadia --config config/ambient.yaml simulate wohnzimmer --at 20:00 --motion --lux 14
uv run circadia --config config/ambient.yaml simulate wohnzimmer --at 21:00 --presence --mode movie
uv run --env-file .env circadia --config config/ambient.yaml explain wohnzimmer --json
uv run circadia schema
```

`discover` reads Zigbee devices and optionally Hue lights and scenes. `plan` and `simulate` work offline. The simulation assumes online sensors and a new visit. Use [replay](replay.md) for a sequence. `explain` reads the service status and retained room state, then uses your local plan to show the next scheduled change. Use the same configuration as the service. Add `--json` to get structured reports. The [JSON Schema](../config/circadia.schema.json) enables editor completion. Run `check` as well for cross-references, room membership and duplicate times.

## Use an existing Hue scene

Put the Hue scene UUID in `hue_scene_id`. An external agent can edit this YAML directly. A room’s `schedule` extends the shared schedule by default. To discard all shared times and phases, explicitly set `replace_schedule: true` and supply a complete room schedule. Add the scene and room schedule to the existing sections as shown below.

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

While `circadia run` is active, it checks the file about once a second. Changes to scenes, modes, schedules, transitions, thresholds and durations are validated together and take effect on the next automatic decision. A running timer keeps its original deadline. A manual selection has priority. The service logs `config_reloaded` on success or `config_reload_rejected` when it keeps the last valid plan. Changes to the timezone, assigned hardware or sensor bindings require a restart.

Publish updates by replacing the file atomically where possible. If Docker bind-mounts the configuration as an individual file, mount its directory for atomic replacement to be visible inside the container.
