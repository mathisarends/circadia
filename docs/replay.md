# Replaying recordings

Try the [hallway recording](../examples/hallway.jsonl) with a virtual clock
and simulated lights. Replay uses the same [lighting rules](../engine/src/circadia/domain/decision.py)
as the live service.

```sh
uv run circadia replay examples/hallway.jsonl
```

The light comes on 1 second into the recording. At 12 seconds, another
movement restarts the 30-second countdown. The light goes out at 42 seconds.
Add `--start 2026-12-12T20:30:00+01:00` to try the same visit in the evening.

## Write a recording

Each line is a JSON object with `at` (whole seconds, in order) and, if a message arrives at that moment, `topic` and `payload`. Add `"retained": true` to mark a retained message. A line with only `at` lets time pass. Zigbee2MQTT messages go through z2mify's decoder, as in the live service.

To try out disturbances, a line can carry one of these instead of a message:

| Line | What happens |
| --- | --- |
| `{"at":20,"manual":{"room":"study","on":false}}` | Someone changes the light themselves. Leave out `on` for a change of brightness or color. |
| `{"at":21,"manual":{"room":"wohnzimmer","light":"stehlampe","properties":["brightness"]}}` | Protect a lamp by its name or its Hue ID. The optional `on` describes the whole room after the change. Use `false` only when all lamps are off. |
| `{"at":25,"connectivity":{"room":"wohnzimmer","light":"stehlampe","online":false}}` | Hue reports a loss of contact with one lamp. Name the lamp as above and send `"online":true` when it returns. If every lamp in the room is offline, writes to that room fail. |
| `{"at":30,"lights":"unavailable"}` | Every light command fails until a line with `"lights":"available"`. |

[disturbances.jsonl](../examples/disturbances.jsonl) shows both. [outage.jsonl](../examples/outage.jsonl) and [scene_request.jsonl](../examples/scene_request.jsonl) show how the lights recover:

```sh
uv run circadia replay examples/disturbances.jsonl
```

The output is one JSON event per line, with a summary of successful light commands at the end. The clock is virtual and the lights are simulated, so a replay can't show how Circadia tells your changes from its own.

## Two people in one room

```sh
uv run circadia --config config/zones.yaml replay examples/zones.jsonl --start 2026-12-12T20:00:00+01:00
```

The [zone example](../config/zones.yaml) uses two presence sensors. Follow the
[recording](../examples/zones.jsonl) in seconds from the start.

| Second | What changes |
| --- | --- |
| 1 | Someone sits on the sofa. The evening scene lights the room. |
| 6 | A second report from the sofa leaves the original dwell timer running. |
| 11 | The reading rule takes the floor and ceiling lamps. |
| 15 | Someone sits down at the table. The table rule wins the pendant and shared ceiling lamp. |
| 20 | Someone adjusts the floor lamp. Circadia protects it. |
| 25 | The table clears. The pendant turns off and the ceiling lamp returns to reading light. |
| 40 | The sofa clears. The room countdown starts. |
| 70 | The room switches off and the manual choice ends. |

In a command, `scene` is the baseline. The `zones` mapping shows the selected
zone recipes, `only` limits the write to changed lamps and `protected` excludes
manual choices. A lamp listed in `restore` gets its own saved state back after
a power interruption. The journal's `state.context.zones.applied` tracks
successful scene writes. The live [MQTT state](mqtt.md) combines those rules
with manual choices in `lamp_rules`.

## External modes and changing daylight

Use the [studio example](../config/adaptive.yaml) for both recordings.

```sh
uv run circadia --config config/adaptive.yaml replay examples/context.jsonl --start 2026-12-12T20:00:00+01:00
uv run circadia --config config/adaptive.yaml replay examples/daylight.jsonl --start 2026-12-12T20:00:00+01:00
```

In [the TV recording](../examples/context.jsonl) a retained signal at 2 s
is ignored. Playback starts at 5 s and selects cinema at 8 s. A one-second
pause is too short to change the scene. The next pause releases cinema at
18 s. The player goes silent after 25 s and its last signal expires at 55 s.
Bedtime takes over at 60 s. Confirmed vacancy clears it at 95 s, so the next
arrival gets evening light.

In [the window recording](../examples/daylight.jsonl) one seated occupant
stays through a passing cloud, opening blinds and dusk. Compare the brightness
and Kelvin targets at 14, 24 and 34 s. The reading lamp is protected after 35 s.
The sensor goes offline at 46 s. Adjustment resumes with fresh lux at 90 s.
The final long pause exercises the maximum reading age.

## Try both kinds of switch

```sh
uv run circadia --config config/ambient.yaml replay examples/switches.jsonl --start 2026-12-12T22:58:00+01:00
```

In [this living room recording](../examples/switches.jsonl), the first visit starts just before the night phase. At 5 seconds someone switches the room off in Hue. The floor lamp loses power and comes back online at 20 seconds. Circadia confirms off at 21 seconds even though the sofa is occupied.

At 25 seconds both presence sensors are clear. Five minutes later the visit ends. The next arrival at 330 seconds selects the new night scene, `orientierung`. When the floor lamp returns a second time at 340 seconds, Circadia restores that scene. The journal timestamps use UTC.
