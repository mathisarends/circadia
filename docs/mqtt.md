# MQTT reference

For household presence, room discovery, live sensor changes and temporary heating requests, see the [home context API](home-context.md).

## What Circadia listens to

| Topic | Message |
| --- | --- |
| `zigbee2mqtt/bridge/devices` | Device list with `ieee_address`, `friendly_name` and the exposes that name each reading |
| `zigbee2mqtt/bridge/state` | `{"state":"online"}` or `{"state":"offline"}` |
| `zigbee2mqtt/<name>/availability` | `{"state":"online"}` or `{"state":"offline"}` |
| `zigbee2mqtt/<name>` | Live sensor data, such as `{"occupancy":true,"illuminance":24}` |
| `circadia/observations/speaker` | Optional [voice recognition metadata](people.md), sent without retain |
| `circadia/rooms/<room>/intent` | A request from you or another client, sent without retain |
| `z2mify/sync/circadia-zigbee` | Broker echoes used on connection and before room deadline checks |

Circadia reads Zigbee2MQTT through [z2mify](https://github.com/mathisarends/z2mify), on a connection of its own with the client ID `circadia-zigbee`. If that connection drops, every room counts it as an outage: occupancy is forgotten and pending switch-offs are cancelled. After the reconnect, the sensors count again once the broker has replayed its retained messages, so a bridge or sensor that went offline in the meantime stays offline. When Circadia's other connection, `circadia-engine`, drops, requests and state updates pause, while the lights stay automated.

Retained sensor readings and retained requests are ignored, so old messages can't switch your lights after a reconnect.

Grant Circadia read and write access to `z2mify/sync/circadia-zigbee`. About twice a second, z2mify sends a unique, non-retained message on this topic. When the broker echoes it, Circadia has queued the preceding sensor reports and idle rooms can check their deadlines. If the echo takes longer than five seconds, Circadia logs `zigbee_sync_timeout`, skips the check and tries again. A retained message or an echo from an earlier connection cannot release a check.

Circadia queues up to 256 live reports while z2mify replays a session. If the replay marker times out, z2mify retries the connection and Circadia discards the old queue. If the broker has never echoed a message, for example because the ACL lacks the topic, z2mify ends the replay after five seconds instead and Circadia handles the queued reports. Deadline checks still need the echo.

`circadia discover` uses its own client ID and needs read/write access to `z2mify/sync/circadia-discover`. `circadia explain` needs read access to `circadia/status` and the room state. Update existing broker policies from [the supplied ACL](../deploy/mosquitto.acl) when enabling these commands.

## What you can ask for

Any lighting intent may include a `correlation_id` string (1 to 128 characters).
Circadia generates one if absent. The [timeline](timeline-api.md) carries it on the request and its immediate effects.

| Intent | Effect |
| --- | --- |
| `{"action":"scene","scene":"evening"}` | Apply a scene now as a manual choice, even in daylight. A failed write is retried for up to a minute, unless a newer choice replaces it or the scene changes |
| `{"action":"off"}` | Switch off the room and keep that choice for the visit under the default manual override policy |
| `{"action":"set_override"}` | Pause automatic scene changes in the room for `pause_for` |
| `{"action":"clear_override"}` | Resume automatic scene changes early |
| `{"action":"mode","mode":"movie"}` | Select a configured mode for this room. It takes effect when the room is occupied, subject to manual choices |
| `{"action":"mode","mode":null}` | Return to the room schedule |
| `{"action":"context","source":"tv","state":"playing"}` | Report a named external state to the room. The configured mapping selects or releases a temporary mode |

For the [ambient example](../config/ambient.yml), send mode changes to `circadia/rooms/wohnzimmer/intent`. An explicit mode lasts until another mode request, removal from the configuration or service restart. It clears pending context signals and ignores new ones until released.

For [temporary modes](configuration.md#external-modes) send non-retained JSON to
`circadia/rooms/studio/intent`. A client or integration translates device events
into these messages and periodically repeats the current state before its TTL ends.

| Source | Select | Release |
| --- | --- | --- |
| Player | `{"action":"context","source":"tv","state":"playing"}` | `{"action":"context","source":"tv","state":"paused"}` |
| Workstation | `{"action":"context","source":"computer","state":"active"}` | `{"action":"context","source":"computer","state":"locked"}` |
| Bedtime | `{"action":"context","source":"bedtime","state":"asleep"}` | `{"action":"context","source":"bedtime","state":"awake"}` |

Unknown sources and states are rejected. After a restart or reconnect, send
a fresh signal. Old retained requests are ignored. A disconnected producer
can no longer renew its mode. A connection loss alone does not clear a mode early.

Scenes must exist in the configuration. A scene request requires the Zigbee bridge and all of the room's activity sensors to be online. Writes to Hue also require a connected Hue event stream.

## What Circadia publishes

| Topic | Message |
| --- | --- |
| `circadia/events` | Optional [timeline stream](timeline-api.md) of committed entries, QoS 1, never retained |
| `circadia/status` | Retained `online` once connected, subscribed and every room's state is published, otherwise `offline` (also the Last Will) |
| `circadia/rooms/<room>/state` | Retained JSON with the room's current state. Cleared when the running service drops the room from its configuration |

A room state includes `observed_at`, `occupied`, `light_on`, `scene`, `lux` and `battery`. The `bridge` and `online` fields report the Zigbee bridge and the set of online sensors. Times are in UTC, and unknown values are `null`.

| Field | Meaning |
| --- | --- |
| `zigbee_ready` | The Zigbee bridge and all configured motion and presence sensors are online. A healthy sensor can still trigger entry when another is missing. Hue connectivity is checked separately when a light command is sent. |
| `vacancy_deadline` | When the room is due to be marked vacant and the light switched off. A room that [warns first](configuration.md#warning-before-lights-out) dims at this time and then moves the deadline. |
| `turn_off_retry_at` | When Circadia can retry a failed switch-off. New activity cancels a vacancy switch-off. An explicit off request still takes priority. |
| `automatic_scenes_paused_until` | When a timed `set_override` request expires. The vacancy timer can end the pause sooner. |
| `manual_override` / `manual_until` | A manual choice has priority. The optional time limit can expire before vacancy. |
| `manual_lights` | Individual holds by Hue light UUID, including reported `properties`, UTC `until` (or null) and `release`. A lamp hold alone leaves the room-wide `manual_override` false. The reason is `manual_lights` during normal occupancy. |
| `lamp_rules` | The winning `rule` and `scene` by light UUID. Examples include `schedule`, `mode.movie`, `manual` and `sofa.leselicht` for a rule at the sofa. A null scene means there is no confirmed scene for that lamp. Check `unreachable_lights` separately. |
| `mode` / `reason` | Selected mode and the reason for the last room decision. `manual_off` means a deliberate off choice, `manual` another manual adjustment, `hands_off` a schedule entry or mode that leaves the lamps to you, `warning` that the lamps are dimmed before lights-out. |
| `mode_source` / `mode_expires_at` | Winning external source and UTC deadline including a pending release. Explicit modes show `intent` and no deadline. |
| `adaptive_brightness` / `adaptive_kelvin` / `adaptive_at` | Last confirmed adaptive targets and timestamp of the last independent daylight sample. Kelvin applies only to white recipes that specify it. |
| `unreachable_lights` | Hue light UUIDs whose devices have reported a connectivity loss. `explain` shows their configured aliases where available. Power reports can be stale during the outage. |
| `reconcile_at` | Earliest time to recheck the room after the last lamp returns. May stay pending until occupancy is known. |
| `ambient_lux` / `ambient_at` / `ambient_sensor` | Last daylight sample from before the lamps came on, its time and source. Compare with `lux`, the latest raw reading. |
| `active_sensors` | Sensors with a last positive reading during the current visit. |
| `fading_until` | Estimated end of the fade-out. A returning visitor interrupts it. |

For compatibility, the state also includes `ready`, `off_at` and `override_until`. They report Zigbee readiness, the vacancy deadline or switch-off retry, and the automatic scene pause, respectively. Check `circadia/status` before relying on a retained room state.

Rooms with a climate sensor also publish `climate`. Its `temperature_at`
records the sample time separately from the room update. Its `temperature` (°C),
`humidity` (%), `indoor_g_m3` and `outdoor_g_m3` are null when unavailable.
`advice` is one of `unknown`, `normal`, `wait`, `outside_humid`, `ventilate`
or `airing`. The latter means a rapid drop at a radiator suggests an open
window. It cannot confirm the position of the window.

## Logs

A broker disconnect includes the connection error in
`zigbee_disconnected`. Circadia waits for `Resynced` before using retained
availability. A bridge-only reconnect may skip unchanged availability reports,
so rooms recover the last published device status and wait for fresh activity.
See [z2mify's reconnect behavior](https://github.com/mathisarends/z2mify/issues/25).

Both replay and the service journal `invalid_payload` for malformed messages.
Messages that z2mify skips carry a topic and error with an empty room. This
includes malformed entries and exposes in the device list. Invalid sensor fields
carry the room and sensor ID.

The service writes its events and diagnostics to stdout as JSON lines, and Compose rotates them. To save them for a closer look:

```sh
docker compose logs --no-log-prefix ambient-engine > local/events.jsonl
```
