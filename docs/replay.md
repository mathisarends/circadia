# Replaying recordings

You can write your own recordings, too. Each line is a JSON object with `at` (whole seconds, in order) and, if a message arrives at that moment, `topic` and `payload`. Add `"retained": true` to mark a retained message. A line with only `at` lets time pass.

Zigbee2MQTT messages go through z2mify as in the live service. z2mify only reports the values a device exposes, so each entry in `zigbee2mqtt/bridge/devices` needs a `definition` with its `exposes`. Recordings from Zigbee2MQTT include them, and the [examples](../examples) show the minimum.

To try out disturbances, a line can carry one of these instead of a message:

| Line | What happens |
| --- | --- |
| `{"at":20,"manual":{"room":"study","on":false}}` | Someone changes the light themselves. Leave out `on` for a change of brightness or color. |
| `{"at":30,"lights":"unavailable"}` | Every light command fails until a line with `"lights":"available"`. |

[disturbances.jsonl](../examples/disturbances.jsonl) shows both. [outage.jsonl](../examples/outage.jsonl) and [scene_request.jsonl](../examples/scene_request.jsonl) show how the lights recover:

```sh
uv run circadia replay examples/disturbances.jsonl
```

The output is one JSON event per line, with a summary of successful light commands at the end. The clock is virtual and the lights are simulated, so a replay can't show how Circadia tells your changes from its own.
