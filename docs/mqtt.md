# MQTT reference

## What Circadia listens to

| Topic | Message |
| --- | --- |
| `zigbee2mqtt/bridge/devices` | Device list with `ieee_address`, `friendly_name` and the exposes that name each reading |
| `zigbee2mqtt/bridge/state` | `{"state":"online"}` or `{"state":"offline"}` |
| `zigbee2mqtt/<name>/availability` | `{"state":"online"}` or `{"state":"offline"}` |
| `zigbee2mqtt/<name>` | Live sensor data, such as `{"occupancy":true,"illuminance":24}` |
| `circadia/rooms/<room>/intent` | A request from you or another client, sent without retain |
| `z2mify/sync/circadia-zigbee` | Broker echoes used on connection and before room deadline checks |

Circadia reads Zigbee2MQTT through [z2mify](https://github.com/mathisarends/z2mify), on a connection of its own with the client ID `circadia-zigbee`. If that connection drops, every room counts it as an outage: occupancy is forgotten and pending switch-offs are cancelled. After the reconnect, the sensors count again once the broker has replayed its retained messages, so a bridge or sensor that went offline in the meantime stays offline. When Circadia's other connection, `circadia-engine`, drops, requests and state updates pause, while the lights stay automated.

Retained sensor readings and retained requests are ignored, so old messages can't switch your lights after a reconnect.

Grant Circadia read and write access to `z2mify/sync/circadia-zigbee`. About twice a second, z2mify sends a unique, non-retained message on this topic. When the broker echoes it, Circadia has queued the preceding sensor reports. Each room checks its deadlines after processing its pending events. If the echo takes longer than five seconds, Circadia logs `zigbee_sync_timeout`, skips the check and tries again. A retained message or an echo from an earlier connection cannot release a check.

On reconnect, z2mify 0.6 starts a new session if the broker fails to echo the replay marker within five seconds.

## What you can ask for

| Intent | Effect |
| --- | --- |
| `{"action":"scene","scene":"evening"}` | Apply a scene now as a manual choice, even in daylight. A failed write is retried for up to a minute, unless a newer choice replaces it or the scene changes |
| `{"action":"set_override"}` | Pause automatic scene changes in the room for the configured duration |
| `{"action":"clear_override"}` | Resume automatic scene changes early |

Scenes must exist in the configuration. A scene request requires the Zigbee bridge and all of the room's sensors to be online. Writes to Hue also require a connected Hue event stream.

## What Circadia publishes

| Topic | Message |
| --- | --- |
| `circadia/status` | Retained `online` after subscription and successful publication of every room's initial state, otherwise `offline` (also the Last Will) |
| `circadia/rooms/<room>/state` | Retained JSON with the room's current state |

A room state includes `observed_at`, `occupied`, `light_on`, `scene`, `lux` and `battery`. The `bridge` and `online` fields report the Zigbee bridge and the set of online sensors. Times are in UTC, and unknown values are `null`.

| Field | Meaning |
| --- | --- |
| `zigbee_ready` | The Zigbee bridge and all configured room sensors are online. Hue connectivity is checked separately when a light command is sent. |
| `vacancy_deadline` | When the room is due to be marked vacant and the light switched off. |
| `turn_off_retry_at` | When Circadia can retry a failed switch-off. New activity or loss of sensor availability cancels it. |
| `automatic_scenes_paused_until` | When a timed `set_override` request expires. The vacancy timer can end the pause sooner. |
| `manual_override` | Whether a manual switch, adjustment or scene selection has priority. |

For compatibility, the state also includes `ready`, `off_at` and `override_until`. They report Zigbee readiness, the vacancy deadline or switch-off retry, and the automatic scene pause, respectively. Check `circadia/status` before relying on a retained room state.

## Logs

The service writes its events and diagnostics to stdout as JSON lines, and Compose rotates them. To save them for a closer look:

```sh
docker compose logs --no-log-prefix ambient-engine > local/events.jsonl
```
