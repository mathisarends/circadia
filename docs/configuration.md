# Configuration

Your home is one YAML file. Every command takes it as `--config FILE`.

```yaml
timezone: Europe/Berlin

scenes:
  bright: {brightness: 85, warmth: 20}
  warm: {brightness: 45, warmth: 63}

defaults:
  schedule:
    06:30: bright
    18:30: warm

rooms:
  hallway:
    name: Hallway
    dark_below_lux: 80
    lamps:
      ceiling: {hue: Hallway Ceiling}
    sensors:
      door: {zigbee: hallway/door, detects: motion}

    turn_off_after: 30s

ids:
  hue_lamps:
    Hallway Ceiling: 00000000-0000-4000-8000-000000000001
  zigbee:
    hallway/door: "0x0000000000000001"
```

A room first says what is in it, then how it behaves.

| Part | Says | Written by |
| --- | --- | --- |
| [Equipment](#rooms-lamps-and-sensors) | Lamps, sensors and measured light levels | `init`, `sync` and `calibrate`, or you |
| [Behavior](#light-and-schedule) | Schedule, scenes, modes and timeouts | You. `defaults` holds what all rooms share. |

A room names its lamps and sensors as Hue and Zigbee2MQTT show them. `ids` at
the end of the file ties each of these names to its device. `init` and `sync`
write that list, so you rarely read it.

There is one way to write each thing:

- Names start with a lower-case letter, followed by `a-z`, `0-9`, `_` or `-`.
- Durations carry their unit, such as `200ms`, `30s`, `5m` or `2h`.
- Local times are `HH:MM`. IEEE addresses and colors need quotes.
- Unknown keys are errors. YAML anchors and aliases are not supported.

## Generate the file

Start with sensors already paired to Zigbee2MQTT and lights grouped into rooms
on the Hue Bridge. Copy [the environment template](../.env.example) to `.env`
and set `MQTT_USERNAME`, `MQTT_PASSWORD`, `HUE_BRIDGE_IP` and `HUE_APP_KEY`.
Set `MQTT_HOST` and `MQTT_PORT` for a remote broker. If you need a Hue key,
run `uv run python -c "from hueify.onboarding import setup; setup()"` in a
private terminal and follow the link-button prompt. Keep the printed values
out of logs and version control. Check the [MQTT permissions](mqtt.md) for
discovery and room state.

```sh
uv run --env-file .env circadia init --interactive --output local/home/circadia.yaml
uv run circadia --config local/home/circadia.yaml check
uv run circadia --config local/home/circadia.yaml show wohnzimmer
uv run --env-file .env circadia --config local/home/circadia.yaml run --simulate-lights
```

Omitting `--output` prints the file for review. An existing file is never
overwritten. The default timezone is `Europe/Berlin`. Use
`--timezone Europe/Vienna --location 48.21 16.37` for a different home with
an evening phase at local sunset. Without coordinates, evening starts at 18:30.

- Hue knows which lamp belongs to which room. Zigbee2MQTT knows nothing about
  rooms, so Circadia guesses from the name. `Wohnzimmer/Sofa` and `Wohnzimmer Sofa`
  both match the Hue room `Wohnzimmer`. In interactive mode press Enter to accept,
  type another room or enter `-` to skip. Agents can repeat
  `--assign 0x0000000000000002=wohnzimmer` with different addresses.
- `detects` follows from what a sensor reports: `presence` for ongoing presence,
  `occupancy` for motion, only a light level for daylight. Check these choices for
  your hardware.
- Lamps that can only be dimmed get `tone: fixed`.
- Hue scenes of a room end up in its `hue_scenes`. Circadia uses them once you
  [name them in a schedule](#use-a-hue-scene).
- Lamps that share a name in Hue get the name of their room, such as
  `Deckenlicht (Flur)`.

For offline editing, save the UTF-8 output of `circadia discover --hue --json`
privately or use [the sample inventory](../examples/inventory.json). The following
walkthrough needs neither credentials nor a running service.

```sh
uv run circadia init --inventory examples/inventory.json --output local/demo/circadia.yaml
uv run circadia --config local/demo/circadia.yaml calibrate wohnzimmer --lux 48 52 50 --apply
uv run circadia --config local/demo/circadia.yaml simulate wohnzimmer --motion --at 20:30 --lux 50
uv run circadia --config local/demo/circadia.yaml simulate wohnzimmer --motion --at 20:30 --lux 60
```

## Keep up with your hardware

`sync` compares your rooms with Hue and Zigbee2MQTT. It finds new rooms, lamps,
sensors and Hue scenes, lamps that moved to another Hue room, new names and
hardware that is gone. It only proposes. Nothing changes until you accept.

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml sync
uv run --env-file .env circadia --config local/home/circadia.yaml sync --interactive
uv run --env-file .env circadia --config local/home/circadia.yaml sync --accept flur.lamps.spiegel
uv run --env-file .env circadia --config local/home/circadia.yaml sync --ignore garage --accept all
```

Each proposal has a key such as `flur.lamps.spiegel`. `--ignore` records a device
under `ignored`, so that `sync` stays quiet about it. A sensor whose room cannot be
guessed needs `--assign IEEE=ROOM`.

- Only the affected entries change. Comments and the order of the file stay as they are.
- A new room with a lamp and a motion or presence sensor is automated as soon as you
  accept it. It follows your `defaults`. Without a light sensor it also gets
  `turn_on_when: always`.
- If Hue no longer has a room, accepting that removes the room with all its settings.
- A new name in Hue or Zigbee2MQTT changes the room and `ids`. The device stays the same.
- Names under `ids` that no room uses any more are removed.
- A change that breaks the file is refused, for example removing a lamp that a scene names.

Use `--json` for agents and `--inventory FILE` to work from a saved inventory.

## Rooms, lamps and sensors

```yaml
rooms:
  wohnzimmer:
    name: Wohnzimmer
    hue_room: Wohnzimmer
    spots: [sofa, esstisch]
    dark_below_lux: 100
    lamps:
      stehlampe: {hue: Stehlampe, spot: sofa}
      pendel: {hue: Pendel, spot: esstisch}
      regal: {hue: Regal, tone: fixed}
    sensors:
      eingang: {zigbee: wohnzimmer/eingang, detects: motion}
      sofa: {zigbee: wohnzimmer/sofa, detects: presence, spot: sofa}
      fenster: {zigbee: wohnzimmer/fenster, detects: daylight}
    hue_scenes:
      polarlicht: Polarlicht

ids:
  hue_rooms:
    Wohnzimmer: 00000000-0000-4000-8000-000000000010
  hue_lamps:
    Stehlampe: 00000000-0000-4000-8000-000000000001
    Pendel: 00000000-0000-4000-8000-000000000002
    Regal: 00000000-0000-4000-8000-000000000003
  hue_scenes:
    Wohnzimmer:
      Polarlicht: 00000000-0000-4000-8000-000000000020
  zigbee:
    wohnzimmer/eingang: "0x0000000000000001"
    wohnzimmer/sofa: "0x0000000000000002"
    wohnzimmer/fenster: "0x0000000000000004"
```

- **`hue`** and **`zigbee`** name a lamp or sensor as Hue and Zigbee2MQTT show it.
  Zigbee2MQTT names such as `wohnzimmer/sofa` show the room at a glance.

- **`spots`** are the places in a room that matter to you. Give a lamp or sensor
  a `spot`, and [a rule](#light-a-part-of-the-room) can refer to it.
- **`detects`** is `motion`, `presence` or `daylight`. Use `daylight` only for a
  sensor that cannot see the lamps of its room.
- **`tone: fixed`** marks a lamp that can only be dimmed. Scenes set its brightness.
- **`hue_room`** names the Hue room that `sync` compares. Its Hue scenes are listed
  under its name in `ids`.
- **`ids`** ties each name to the ID of its device. Hue scenes are listed per Hue
  room, because two rooms may each have a scene called `Hell`. `ignored` keeps IDs,
  because the devices there have no place in a room.
- **`field`**, **`lux_field`** and **`battery_field`** select a Zigbee2MQTT property
  of a sensor, for example `field: occupancy_left` for one endpoint. Without them
  Circadia uses what Zigbee2MQTT declares, including binary values such as `"ON"`.
  A presence sensor that only declares `occupancy`, like many radar sensors, is read there.
  An undeclared activity key must carry a JSON boolean. A sensor without a usable
  reading is logged as `sensor_without_capability`.

Each lamp and each sensor belongs to one room. The file keeps working when you
rename a device in Hue or Zigbee2MQTT. `sync` then proposes the new name.

Circadia automates every room with at least one lamp and a motion or presence
sensor. It leaves other rooms alone, and `check` names them. To switch a room by
hand although it has both, [schedule](#schedule) `manual` there.

Light levels describe a sensor in its place. You rarely write them by hand, see
[calibration](#calibrate-daylight).

| Key | Default | Meaning |
| --- | --- | --- |
| `dark_below_lux` | 100 | Below this level the room is dark and gets light on entry. |
| `hysteresis_lux` | 10 | A dark room counts as bright again this far above that level. |
| `max_age` | `5m` | How long a light level stays valid. |
| `daylight_from` | | Which sensor to use. Needed if several have `detects: daylight`. |
| `bright_above_lux` | | Where [adaptive lamps](#follow-the-daylight) reach their bright end. |
| `adaptive_step_lux` | 5 | Smaller changes leave adaptive lamps alone. |

## Light and schedule

### Scenes

A light is a `brightness` with either `warmth` or a `color`. Brightness and warmth
run from 0 to 100. Warmth 0 is cold daylight, 100 is candlelight. Brightness 0 is off.

```yaml
scenes:                                  # one light for every lamp of a room
  hell: {brightness: 85, warmth: 28}
  warm: {brightness: 40, warmth: 67}

rooms:
  wohnzimmer:
    scenes:                              # one light per lamp, for this room only
      abendrot:
        stehlampe: {brightness: 35, warmth: 76}
        tv_licht: {brightness: 20, color: "#FF914D"}
```

Lamps that a room scene leaves out are off. `check` lists them as a hint. Scenes for
all rooms and scenes of a room share one set of names.

<details>
<summary>How warmth relates to Kelvin</summary>

Warmth is spread evenly in mired between 6500 K (0) and 2000 K (100), so that equal
steps look equally large. Some values: 20 is 4483 K, 28 is 3988 K, 52 is 2995 K,
63 is 2689 K, 76 is 2399 K, 87 is 2198 K. MQTT states and logs show Kelvin.

</details>

### Schedule

A schedule names a scene for each start time. The last entry carries on across
midnight. Use a local time, or a phase if several rooms or rules share it.

```yaml
location: {latitude: 52.52, longitude: 13.405}   # only for sunrise and sunset
phases:
  day: 06:30
  evening: sunset
  night: 23:00

defaults:
  schedule: {day: hell, evening: warm, night: orientierung}

rooms:
  wohnzimmer:
    schedule: {evening: abendrot}                # day and night as in the defaults
  flur:
    schedule: {22:00: orientierung}              # one more entry
  arbeitszimmer:
    schedule: {night: manual, evening: skip}
```

Three words are reserved:

| Word | Meaning |
| --- | --- |
| `off` | The lamps stay off. Also works as the scene of a mode or rule. |
| `manual` | Circadia leaves the lamps alone, also when the room empties. Explicit [MQTT requests](mqtt.md) still work. The next entry takes over again. Also works as the scene of a mode. |
| `skip` | Drops an inherited entry. The entry before it carries on. |

Not every day has a sunrise or sunset everywhere. Include one fixed time.

### Defaults and rooms

A room inherits every setting below that it doesn't write itself, level by level. Here
`flur` keeps `enter` and `phase_change` and replaces `leave`:

```yaml
defaults:
  turn_off_after: 2m
  transitions: {enter: 200ms, phase_change: 15m, leave: 8s}
rooms:
  flur:
    transitions: {leave: 3s}
```

`circadia show flur` prints the combined result. A light is a single value. It is
never mixed from two places.

| Key | Default | Meaning |
| --- | --- | --- |
| `schedule` | | A scene per phase or time. |
| `turn_on_when` | `dark` | `dark` compares the daylight with `dark_below_lux`. `always` ignores it. |
| `turn_off_after` | `2m` | Time until lights-out. Starts after the last motion, or once all presence sensors report clear. |
| `transitions` | `0s` each | Fades for `enter`, `phase_change` and `leave`. Commands are sent at once, the bridge performs the fade. `warn` sets the [warning before lights-out](#warning-before-lights-out). |
| `manual_override` | `until_empty` | How long a [manual change](#manual-control-and-wall-switches) lasts. A duration also limits it while someone is there. |
| `pause_for` | `30m` | How long the MQTT action `set_override` pauses the schedule. Also the least time that light chosen for an empty room stays on. |
| `modes` | | A scene per mode, see below. |
| `contexts` | | [Devices that select a mode](#external-modes). |
| `adaptive` | | [Dim while daylight rises](#follow-the-daylight). |
| `wake_up` | | [Brighten the first visit of the day slowly](#wake-up-slowly). |

`rules`, `scenes` and the equipment belong to a single room and have no defaults.

### Warning before lights-out

Motion detectors miss somebody who reads on the sofa. A room can therefore warn before it
goes dark. After `turn_off_after`, the lamps dim to 40% of their brightness within three
seconds and stay there for the rest of `warn`. Then the `leave` fade starts.

Any motion brings back exactly the light from before, including lamps you adjusted by
hand. So does using the lights or choosing a scene or mode, which also starts
`turn_off_after` over.

```yaml
rooms:
  wohnzimmer:
    transitions: {warn: 15s}
```

Without `warn`, or with `0s`, the lamps fade out at once. That suits a hallway, which you
only pass through. Scenes of at most 10% brightness also just fade out, unless you adjusted
a lamp. The warning never makes a lamp brighter.

### Wake up slowly

The day phase begins at a fixed time, even when you sleep longer. Without a ramp, the
first trip to the bathroom gets the full light of the day.

```yaml
rooms:
  flur:
    wake_up: {after: day, over: 10m}
```

The first visit after the phase `day` begins starts with the light of the night, the
scene scheduled just before `day`. Over the next ten minutes the bridge brightens the
lamps to the scheduled scene. A later visit continues where the ramp is by then, so
the light never jumps back. After the ramp, visits get the scheduled scene at once.
Each ramp needs a night before it. After a restart during the day, the day keeps its
light until the next morning.

Both scenes need one white light for all lamps, and the scheduled one must be
brighter. Otherwise the light comes at once. `check` points out a scene for the phase
that cannot blend. A mode, a manual choice or an adjusted lamp ends the ramp for that
visit. Adaptive light
already sets the brightness, so a room uses either `wake_up` or `adaptive`.

### Use a Hue scene

`init` and `sync` find the Hue scenes of a room. Use their names like any other scene
in a schedule or mode.

```yaml
rooms:
  wohnzimmer:
    hue_room: Wohnzimmer
    hue_scenes:
      polarlicht: Polarlicht
    schedule: {evening: polarlicht}
```

`polarlicht` is the name in your schedule. `Polarlicht` is the scene of the Hue room
`Wohnzimmer`, which `ids` lists.

Changes you make to the scene in the Hue app apply the next time Circadia recalls
it. The scene may only contain lamps of that room. If the room has rules, it must
include their lamps, so that each one can return to the scene. [Rules](#light-a-part-of-the-room)
cannot use Hue scenes, because a rule sets single lamps.

### Modes

```yaml
rooms:
  wohnzimmer:
    modes: {movie: kino}
```

A client selects a mode with a [mode intent](mqtt.md), for example from a media
player or a bedtime routine. An occupied room with a mode uses that scene even in
daylight. Clearing the mode restores the schedule. A manual choice wins over both.
Mode names have no built-in sensors or integrations.

### External modes

The [studio](../config/adaptive.yaml) maps states from a player, a
computer and a bedtime routine to room modes. Send a [context intent](mqtt.md)
on each change and repeat the active state before its `ttl` expires.

```yaml
modes: {movie: cinema, work: bright, sleep: dim}
contexts:
  tv:
    states: {playing: movie, paused: null, stopped: null}
    priority: 20
    debounce: 3s
    ttl: 30s
  bedtime:
    states: {asleep: sleep, awake: null}
    priority: 30
    ttl: 8h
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

### Follow the daylight

This needs a sensor with `detects: daylight`. Check that switching the lamps on and
off leaves its reading steady. Set `bright_above_lux` to the level at which the lamps
should reach their bright end. The [studio](../config/adaptive.yaml) uses both.

```yaml
adaptive:
  dark: {brightness: 85, warmth: 52}       # without any daylight
  bright: {brightness: 25, warmth: 20}     # at bright_above_lux
  phases:
    evening:
      dark: {brightness: 55, warmth: 87}
      bright: {brightness: 10, warmth: 52}
```

Between the two settings the lamps vary linearly. Each phase can have its own pair.
`dark` must be at least as bright and as warm as `bright`. Warmth only applies to
lamps that show white light. Colored lamps, lamps that are off, Hue scenes, mode
scenes, rules and manual choices keep their light. When a Hue inventory is
available, Circadia respects each lamp's reported minimum dim level and white
temperature range.

The controller smooths observations exponentially over `interval` (default `10s`,
minimum `2s`). It keeps approaching the last reading until that reading exceeds
`max_age`, so a sensor may go quiet once its value settles. Choose a `max_age`
longer than the sensor's reporting interval. Changes smaller than
`adaptive_step_lux` accumulate before moving the target. During a phase, updates
are limited to five brightness points and 150 K per interval. They fade over up to
five seconds. Phase changes respect the new settings and fade over at least five
seconds. On stale or missing data the controller holds the last confirmed levels
within those limits. A new visit without a fresh reading starts at `dark`. Reloaded
settings continue from the confirmed levels. Increasing daylight never switches a
lamp off.

### Light a part of the room

Use rules if different lamps in one room should follow different detectors.
[The complete example](../config/zones.yaml) has a sofa and a table. Both are
`spots`, each with a presence sensor.

```yaml
rules:
  - {at: esstisch, scene: tischlicht}
  - {at: sofa, after: 10s, phases: [evening], scene: leselicht}
scenes:
  tischlicht:
    pendel: {brightness: 65, warmth: 52}
    decke: {brightness: 65, warmth: 52}
  leselicht:
    stehlampe: {brightness: 55, warmth: 52}
    decke: {brightness: 10, warmth: 76}
```

For each lamp **the topmost matching rule wins**. Here the table gets the shared
ceiling lamp until it clears. Then the sofa takes it back if someone is still
reading. A rule only sets the lamps that its scene names and leaves the others
alone. With a scene for all rooms it sets the lamps at its own spot.

The room's normal occupancy and daylight checks still govern entry. Any active
detector at the spot starts the timer for `after` (default zero). Repeated reports
preserve the start time while the spot remains occupied. A motion detector counts
until it reports clear or `turn_off_after` passes since its last motion. For someone
sitting still, use a presence sensor. The last person leaving starts the usual room
countdown without flashing back to the schedule. Omit `phases` for all times. They
follow the shared phases, even when a room has its own schedule.

Circadia uses the first applicable choice for each lamp:

1. A manual room choice or an individual lamp adjustment.
2. The selected room mode.
3. The topmost matching rule.
4. The scheduled scene.

Rule changes use the short `enter` transition and update only affected lamps.
Use `explain` to see which rule controls each lamp. `check` mentions rules that
can never win.

## Manual control and wall switches

The default is `manual_override: until_empty`. Turn up the reading lamp in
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

With `turn_off_after: 5m`, all presence sensors must report clear and the room
must remain empty for five minutes. Returning during those five minutes keeps
the override. With motion detectors alone, the timer runs from the last
motion. Once the visit ends, the next entry uses the current mode or phase
and the daylight rule. A room-specific `manual_override: 30m` would also
expire the choice after 30 minutes while occupied, including a manual off.
Keep `until_empty` for rooms where an off choice must last the whole visit.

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

## Daylight and failures

With `dark_below_lux: 100` and `hysteresis_lux: 15`, a reading below 100 lx counts
as dark. Once dark, the sensor must reach 115 lx to count as bright. Circadia uses
the sensor in `daylight_from`, otherwise the one with `detects: daylight`, otherwise
the newest reading from any sensor of the room.

Readings while the lamps are lit or fading out remain visible as raw telemetry. They never block a later entrance. If the daylight reading is missing or too old, the room favors providing light. Increasing daylight alone never turns off an occupied room. Fresh activity and lux can be delivered separately. Invalid fields are logged independently.

Set `advanced.last_seen: ISO_8601` in Zigbee2MQTT to identify delayed reports.
Without a source timestamp, z2mify uses the arrival time. Circadia ignores motion
and presence readings older than the last accepted activity from that detector.
It still processes lux and battery independently.

Use the supplied Zigbee2MQTT settings with `advanced.cache_state: false` and `cache_state_send_on_startup: false`. A full cached payload can repeat old movement as if it were new. Retained sensor reports are ignored. When availability is disabled a live reading provides evidence that its sender is online. An explicit offline state wins. An unavailable presence detector can keep lights on until fresh vacancy reports arrive.

## Calibrate daylight

Pick a moment when you'd want light on entry, usually at dusk. Leave the lamps
off. With Circadia running, use a second terminal and the same file.

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml calibrate wohnzimmer
uv run --env-file .env circadia --config local/home/circadia.yaml calibrate wohnzimmer --samples 3 --timeout 180 --apply
```

The first command previews a single reading. The second takes a new measurement
and saves it as `dark_below_lux` and `hysteresis_lux` of the room. Choose a
sample count and timeout in seconds that fit your sensor's reporting interval.
Use `--json` on either command for structured output.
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

Only `--apply` writes. It changes these two entries, validates the result, checks
for concurrent edits and replaces the file atomically. The running service picks
up the new level on its next automatic decision. Keep a backup of your file.

## Learn from visits

Collection is off by default. To enable it, add `--learn ROOM` to the live
service command once for each room to study. Use your own device IDs and
credentials. This command controls physical lights.

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml run --learn wohnzimmer
```

In another terminal, inspect the sample counts, uncertainty, reasons for
abstaining and the proposed changes. Only `--apply` writes the light levels and
`turn_off_after` of the room. It recomputes the estimate from the visits available
at that moment and uses the same validation, concurrent-edit check and atomic
replacement as one-time calibration. Keep a backup. A reset deletes observations
for the named room and leaves the YAML file intact.

```sh
uv run circadia --config local/home/circadia.yaml learn wohnzimmer
uv run circadia --config local/home/circadia.yaml learn wohnzimmer --json
uv run circadia --config local/home/circadia.yaml learn wohnzimmer --apply
uv run circadia --config local/home/circadia.yaml learn wohnzimmer --reset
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

## Inspect and edit

```sh
uv run circadia --config config/ambient.yaml check --json
uv run circadia --config config/ambient.yaml show wohnzimmer --date 2026-12-12
uv run circadia --config config/ambient.yaml simulate wohnzimmer --at 20:00 --motion --lux 14
uv run circadia --config config/ambient.yaml simulate wohnzimmer --at 21:00 --presence --mode movie
uv run --env-file .env circadia --config local/home/circadia.yaml explain wohnzimmer --json
uv run --env-file .env circadia discover --hue --json
uv run circadia schema
```

- **`check`** reports every mistake at once with its line and a suggestion. It also
  gives hints about things that are valid but may surprise you. With `--json` each
  entry has `file`, `line`, `path` and `message`.
- **`show`** prints everything that applies to one room, including what it inherits and
  the clock times of sunrise and sunset on that day.
- **`simulate`** plays one arrival offline. It assumes online sensors and a new visit.
  Use [replay](replay.md) for a sequence.
- **`explain`** reads the running service and tells why the room looks the way it does.
- **`discover`** lists Zigbee devices and optionally Hue lights and scenes.
- **`schema`** prints the JSON Schema of the file.

Editors complete and check the file through the checked-in
[schema](../config/circadia.schema.json). Put this in the first line. The path is
relative to the YAML file, here `local/home/circadia.yaml`:

```yaml
# yaml-language-server: $schema=../../config/circadia.schema.json
```

An agent that edits the file can follow this loop: change an entry, run
`check --json` until `valid` is true, then compare `show --json`.

## Change a running home

`circadia run` checks the file about once a second and adopts every valid change
without a restart. This includes moved lamps and sensors, new and removed rooms,
thresholds, scenes and schedules.

- Changes take effect on the next automatic decision. A running timer keeps its
  original deadline. A manual selection has priority.
- A room whose lamps or sensors changed forgets only what depended on them.
  A removed room is no longer automated, and its lamps stay as they are.
- The service logs `config_reloaded` on success. If the file is invalid it logs
  `config_reload_rejected` with the reason and keeps the last valid configuration.
- A new `timezone` needs a restart.

Replace the file atomically where possible.
