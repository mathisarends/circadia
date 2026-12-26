# Home context and heating over MQTT

An assistant such as Cara can use these topics without access to Hue, Zigbee2MQTT or the router. Circadia continues running the home while the assistant is disconnected. The [lighting API](mqtt.md) still works on its original topics. No assistant, backend or timeline database is required for MQTT v1.

## Subscribe

The service uses QoS 1 and JSON for the following topics. Subscribe to
`circadia/status` as well. While disconnected or without `online`, treat cached
reports as unavailable. Rebuild the cache on reconnect. A retained snapshot
describes the latest state. Receiving it does not mean someone just arrived.

Remove a cached entry on an empty payload, even if the deletion arrives twice.
The engine clears removed v1 snapshots on a live reload. On startup it also
checks the broker for obsolete room and person snapshots from a previous run.
Use one engine per topic namespace.

| Topic | Retained | Purpose |
| --- | --- | --- |
| `circadia/v1/home/state` | Yes | Phone presence for the household, before the heating delay |
| `circadia/v1/people/<id>/home` | Yes | Phone presence for one configured person |
| `circadia/v1/rooms/<room>/capabilities` | Yes | Room directory and available controls |
| `circadia/v1/rooms/<room>/activity` | No | Live motion and presence changes |
| `circadia/v1/rooms/<room>/heating/state` | Yes | Heating target and thermostat reports |
| `circadia/v1/rooms/<room>/heating/intent` | No | Client requests a temporary temperature or releases it |

Update the engine permissions in the [broker ACL](../deploy/mosquitto.acl)
before deploying. The optional `cara` account can read household and room data.
Create it in the broker password file if needed. Grant each person's topic
and each room's write access individually. The older lighting snapshots include
device IDs. The new topics use configured aliases. Choose opaque person IDs
if you want to keep names out of topic paths.

## Phone presence

Set `FRITZ_HOST` (defaults to `fritz.box`), `FRITZ_USERNAME` and `FRITZ_PASSWORD`
in the engine environment. Use the phone names shown by the FRITZ!Box. Add
the following top-level settings to your existing home configuration as needed.

```yaml
presence:
  devices: [Phone A, Phone B]
  away_after: 20m
  publish_people: true
  people:
    p1: {devices: [Phone A, Work phone]}
    p2: {devices: [Phone B]}
```

Only `presence.devices` determines the household signal used by heating and Sonos. Profiles can include additional devices. Each device belongs to at most one person. Use the same [phone settings](people.md#connect-phones) for optional private recording.

`publish_people` defaults to `false`. Enabling it publishes each alias without phone names or MAC addresses. A profile starts with its first reading. Subsequent departures require all its phones to stay inactive for `away_after`. A voice-only profile stays unknown. Turning sharing off clears the retained person topics.

```json
{"state":"home","source":"wifi","observed_at":"2026-12-12T19:30:00+00:00","valid_until":"2026-12-12T19:31:30+00:00"}
```

An active phone gives `home`. Only a nonempty group of confirmed inactive
phones gives `away`. With no active phone, a missing or ambiguous device,
an unavailable router or an empty list gives `unknown`. Circadia polls about
every 30 seconds. Treat a report as unknown once its 90-second validity ends.
The heating engine waits for `away_after` before applying the away limit.
A phone can stay at home without its owner. Visitors can be present without
a registered phone.

For a reminder on arrival, wait for a fresh transition from `away` to `home`. Wi-Fi alone cannot identify a room. For a person's estimated room, evidence and uncertainty, enable the [private timeline](people.md#locate-a-resident) and query `GET /api/v1/timeline/people` with its dedicated token. A trusted recognizer can [submit a speaker observation](people.md#report-recognized-speech).

## Room discovery and activity

Subscribe to `circadia/v1/rooms/+/capabilities` for all configured rooms,
including rooms with heating alone. The room ID in the topic is the key used
by the lighting API. The payload includes `name`, `lighting`, `heating`,
`areas` (configured spots), `scenes`, `modes` and the activity `sensors` by
alias with their type and area. Each entry in `contexts` exposes the accepted
`states` and corresponding modes, `ttl_seconds`, `debounce_seconds` and
`priority`. These settings include inherited defaults.

An example event on `circadia/v1/rooms/study/activity` follows.

```json
{"event_id":"7fa08949d0e54ce6a35c544845349039","sensor":"chair","type":"presence","area":null,"active":false,"observed_at":"2026-12-12T19:31:05+00:00"}
```

The first fresh reading and subsequent changes use `type` of `motion` or
`presence`. A sensor reporting clear emits `false` immediately, even while
the light's vacancy countdown runs. Loss of a known reading emits `null`.
Unchanged, retained, out-of-order and more than 15-second-old readings do
not create activity. Deduplicate QoS 1 deliveries by `event_id`. No event
history is replayed after disconnection. Motion alone cannot identify people.

Map microphone and speaker locations to the room IDs. To report playback in the [studio example](../config/adaptive.yml), send `{"action":"context","source":"tv","state":"playing"}` without retain to `circadia/rooms/studio/intent`. Renew the signal before its 30-second lifetime expires. Circadia chooses the configured mode after three seconds and respects manual changes.

## Heating

For a room with a heating plan, subscribe to
`circadia/v1/rooms/bath/heating/state` and send one of the following
non-retained messages to `circadia/v1/rooms/bath/heating/intent`.

| Request | Effect |
| --- | --- |
| `{"action":"set_temperature","temperature":22.5,"duration":"45m"}` | Set an absolute target for a limited time |
| `{"action":"clear_override"}` | End a remote request early |

Use 5–30 °C in half-degree steps and a positive duration up to 24 hours
with a unit such as `30m` or `2h`. For “two degrees warmer”, read
`target_temperature` and add two once. A duplicate request for the same
setpoint can extend the deadline but cannot raise the temperature twice.
Turning a thermostat takes priority. A remote command cannot clear a physical
choice. The remote hold ends on expiry, release, the switch to away or restart.

Window detection can temporarily lower the target even during a remote request.
The snapshot includes `target_temperature`, `mode` (`schedule`, `away`, `early`,
`manual`, `override` or `airing`), `away`, `override_until`, `bridge`, `control` and
`observed_at`. Each alias in `thermostats` has `online`, `switched_off`,
`setpoint`, measured `temperature` and `measured_at`. Measurements remain
null until a device reports them and may be stale while offline.

By default `control` is false. Commands and their setpoint feedback are
simulated, even with live measurements. Only `circadia run --control-heating`
enables writes to assigned thermostats with the required Zigbee2MQTT permissions.
An MQTT acknowledgement confirms delivery to the broker. Check the target, device availability and setpoint
feedback separately before claiming the room has changed.
