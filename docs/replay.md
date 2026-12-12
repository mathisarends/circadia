# Replaying recordings

You can write your own recordings, too. Each line is a JSON object with `at` (whole seconds, in order) and, if a message arrives at that moment, `topic` and `payload`. Add `"retained": true` to mark a retained message. A line with only `at` lets time pass. Zigbee2MQTT messages go through z2mify's decoder, as in the live service.

To try out disturbances, a line can carry one of these instead of a message:

| Line | What happens |
| --- | --- |
| `{"at":20,"manual":{"room":"study","on":false}}` | Someone changes the light themselves. Leave out `on` for a change of brightness or color. |
| `{"at":21,"manual":{"room":"wohnzimmer","light":"stehlampe","properties":["brightness"]}}` | Protect a lamp by name or UUID. The optional `on` describes the whole room after the change. Use `false` only when all lamps are off. |
| `{"at":25,"connectivity":{"light":"stehlampe","online":false}}` | Hue reports a loss of contact with one lamp. Use its configured name or UUID and send `"online":true` when it returns. If every lamp in the room is offline, writes to that room fail. |
| `{"at":30,"lights":"unavailable"}` | Every light command fails until a line with `"lights":"available"`. |

[disturbances.jsonl](../examples/disturbances.jsonl) shows both. [outage.jsonl](../examples/outage.jsonl) and [scene_request.jsonl](../examples/scene_request.jsonl) show how the lights recover:

```sh
uv run circadia replay examples/disturbances.jsonl
```

The output is one JSON event per line, with a summary of successful light commands at the end. The clock is virtual and the lights are simulated, so a replay can't show how Circadia tells your changes from its own.

## Try both kinds of switch

```sh
uv run circadia --config config/ambient.yaml replay examples/switches.jsonl --start 2026-12-12T22:58:00+01:00
```

In [this living room recording](../examples/switches.jsonl), the first visit starts just before the night phase. At 5 seconds someone switches the room off in Hue. The floor lamp loses power and comes back online at 20 seconds. Circadia confirms off at 21 seconds even though the sofa is occupied.

At 25 seconds both presence sensors are clear. Five minutes later the visit ends. The next arrival at 330 seconds selects the new night scene, `orientierung`. When the floor lamp returns a second time at 340 seconds, Circadia restores that scene. The journal timestamps use UTC.
