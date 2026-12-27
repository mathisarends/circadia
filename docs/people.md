# Private presence history

[Recording](timeline.md) is optional. A motion sensor only detects activity. Identifying a resident requires additional evidence and explicit local configuration. Use stable aliases and agree with everyone involved on what to record, who may read it and how long it should stay. Leave personal tracking off for visitors.

## Try two residents

```sh
uv run --locked circadia timeline household.db --simulate examples/household.jsonl
uv run --locked circadia timeline household.db --rebuild
```

In this [example](../examples/household.jsonl), Alex and Sam share the kitchen. Alex moves to the living room for 65 seconds and then leaves. A weak report from the hall has no effect on Sam's location. The CLI has full access to the local file. Treat its output, the database, backups, logs and the home YAML as private.

## Connect phones

```yaml
presence:
  devices: [Phone-A, Phone-B]
  away_after: 5m
  people:
    alex: {devices: [Phone-A]}
    sam: {devices: [Phone-B]}
  accept_speakers: false
  infer_single_occupant: false
```

Set `FRITZ_HOST`, `FRITZ_USERNAME` and `FRITZ_PASSWORD` for the engine. Device names must match the router's list and identify a unique device. A phone can belong to one person. The existing `presence.devices` list alone determines which phones affect heating and [pause on leave](sonos.md). Personal profiles can use additional devices or stand alone.

The engine polls every 30 seconds. Profiles reuse automation readings when all their phones are already in `presence.devices`. Otherwise the engine polls the profiles independently so a slow or unavailable extra device cannot delay the automation poll.

The first reading establishes a baseline. Any active phone indicates home. All of a person's phones must stay inactive for `away_after` (default 20 minutes) to confirm departure. If none are active and any reading is missing, the status becomes unknown. The next complete inactive reading starts a fresh waiting period. A logged departure time is the confirmation time. A phone can also be left behind.

The recorder stores the person alias and result on change and refreshes the baseline hourly. With single-occupant inference enabled, a change records the complete household together. Raw router device names and MAC addresses stay out of these events. A recognized speaker can also be configured with `devices: []`. Their phone status stays unknown.

By default, phone profiles stay off MQTT. Set `presence.publish_people: true` to share the current Wi-Fi status of each alias through the [home context API](home-context.md#phone-presence). This works with recording disabled. Grant each subscriber access to specific aliases in the broker ACL. Room assignments and recognized speech stay out of these snapshots.

## Locate a resident

- With `infer_single_occupant: true`, fresh motion can suggest a room when exactly one configured person is home, every other person is known to be away and exactly one room is occupied. Every person needs a phone for this option. The result is marked `inferred`. Guests can invalidate the assumption.
- With `accept_speakers: true`, an independent recognizer may submit a room and a speaker alias. Circadia performs no biometric matching. It accepts metadata only. The recognizer's confidence must reach 0.8 for a room assignment. A weaker report is kept as uncertain evidence.
- A strong voice observation lasts at most five minutes after the last matching report. A cleared room, departure or a new location can end it earlier. A strong report conflicts with any strong report of the same person in another room less than five seconds earlier. The room stays unknown until fresh evidence resolves the conflict. Speech from someone reported away also produces a conflict. Different people may share a room.
- Reported room assignments never operate lights, heating or playback. A gap interrupts open histories. For single-occupant inference, previously tracked residents count as unknown until their phones report again. The first poll after recovery refreshes all profiles, including unchanged ones. Rebuilding replays the retained evidence and the inference setting captured with each phone report.

## Give clients limited access

Use the [timeline API](timeline-api.md) with separate bearer tokens. Unset permissions are disabled. The general state, period and event routes and `circadia/events` omit personal evidence. The sequence is shared, so numbers may skip. Only grant household history to trusted clients since anonymous motion can still reveal routines.

| Route under `/api/v1/timeline` | Required variable | Result |
| --- | --- | --- |
| `GET /people` | `BACKEND_TIMELINE_PEOPLE_TOKEN` | Phone status, room, evidence, doubt, last update and cursor |
| `GET /people/events` | `BACKEND_TIMELINE_PEOPLE_TOKEN` | Private reports in delivery order with `person`, `room`, `kind`, `since`, `until`, `after` and `limit` |
| `GET /people/stays` | `BACKEND_TIMELINE_PEOPLE_TOKEN` | Complete overlapping stays with `person`, `room`, `metric`, `since`, `until`, `offset` and `limit` |
| `POST /observations/speaker` | `BACKEND_TIMELINE_OBSERVE_TOKEN` | Non-retained MQTT publication receipt |

Use `person.home` for time at home and `person.visit` for room history. An interrupted stay has no confirmed departure. Keep a separate cursor for private reports. Use the same time zone and event ID when retrying.

## Report recognized speech

Configure the engine and backend with the same home. The backend needs `BACKEND_ENGINE_CONFIG` and MQTT credentials. A client with a dedicated broker account can also publish this exact JSON directly to `circadia/observations/speaker` at QoS 1 without retain.

```json
{
  "id": "51000000-0000-4000-8000-000000000022",
  "occurred_at": "2026-12-26T17:03:00Z",
  "room": "hallway",
  "person": "alex",
  "confidence": 0.95
}
```

Use a new UUID and a current offset-aware timestamp for each report. The API and recorder accept reports from the last minute with up to five seconds of clock skew into the future. Unknown aliases, rooms and additional fields are rejected. The first accepted report for an ID wins. Follow the private history by `correlation_id` to confirm delivery. Restrict the input topic to trusted observers in the [broker ACL](../deploy/mosquitto.acl).
