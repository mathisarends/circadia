# Live API

`circadia api` serves the home to screens such as the floor plan. Every screen
holds one WebSocket at `/api/session` and sees the same picture: which lamps are
on, what the sensors measure, why each room is lit as it is, and where rooms,
lamps and sensors sit on the plan. A change made on the phone shows up on every
other open screen within the same message round trip.

The API runs next to the engine, not inside it. It reads the lamps from the Hue
event stream, the sensors from Zigbee2MQTT and each room's decision from
`circadia/rooms/<room>/state`. Requests such as a scene go to the engine as
[MQTT intents](mqtt.md#what-you-can-ask-for), so the engine decides as it does for
every other client. The API keeps running when the engine is down. Requests then
fail with `request_not_delivered` only if the broker cannot be reached.

There is no sign-in yet. Keep the API on a network you trust.

## Start it

```sh
uv run --locked --package circadia-server --no-dev --env-file .env circadia --config local/home/circadia.yaml api
```

It needs `MQTT_USERNAME`, `MQTT_PASSWORD`, `HUE_BRIDGE_IP` and `HUE_APP_KEY`, as
the engine does. Add `--offline` to start without Hue and MQTT: the floor plan and
the preview still work, and room requests fail with `request_not_delivered`.

| Option | Default | Purpose |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Address to listen on. Use `0.0.0.0` to reach it from the phone. |
| `--port` | `8780` | Port to listen on |
| `--floorplan FILE` | `floorplan.yaml` next to `--config` | Where to keep the floor plan |
| `--assets DIR` | | Also serve a built frontend from `/` |
| `--offline` | | Connect neither Hue nor MQTT |

`GET /api/health` answers `{"status":"ok"}` while the server runs, whatever the
state of Hue and MQTT.

## Follow the home

Every screen opens the stream `home.changed` and receives the same changes. Each
change carries the next number `seq`, without gaps. `home.snapshot` returns
everything at once with the number of the last change it includes.

1. Connect and open `home.changed`.
2. Read `home.snapshot`.
3. Skip changes whose `seq` is not greater than the snapshot's.
4. Apply every following change. If a number is missing, go back to step 2. If the
   stream ends or the socket reconnects, go back to step 1.

A screen that falls more than 1024 changes behind misses some. The gap in the
numbers tells it to read a new snapshot. The server closes a connection that
accepts nothing for 10 seconds.

The server sends no changes until a screen opens the stream. Open it once per
session and share the changes between the views. Clients that do not use the
[generated package](#clients) call `home.changed.open` without params and get a
`streamId`. Each change arrives as a `home.changed` notification with this
`streamId` and the change as `payload`. `home.changed.cancel` with the `streamId`
ends the stream and keeps the connection.

| Change `type` | Carries |
| --- | --- |
| `lamp` | `room`, `lamp` and its `status`: `on`, `brightness`, `kelvin` or `color`, `reachable` |
| `sensor` | `room`, `sensor` and its `status`: `online`, `active`, `lux`, `battery`, `reported_at` |
| `room` | `room` and the engine's `status`: `reason`, `occupied`, `scene`, `mode`, `active_sensors`, `next_change`, … |
| `floorplan` | The whole changed `room` of the plan |
| `floorplan_removed` | The id of the removed `room` |

Lamps and sensors use their names from the configuration, such as `study`/`desk`.
Values stay `null` until the device first reports them.

## Methods

| Method | Params | Result |
| --- | --- | --- |
| `home.snapshot` | | Rooms with lamps, sensors, scenes, modes and status, plus the floor plan |
| `floorplan.put_room` | One room of the plan | The saved room. Adds the room or replaces the one with its id. The last change wins. |
| `floorplan.remove_room` | `room` | Nothing. Removing a room that is not on the plan changes nothing. |
| `floorplan.replace` | `rooms` | The new plan, for instance from a suggestion |
| `rooms.apply_scene` | `room`, `scene` | Nothing once the engine has the request |
| `rooms.turn_off` | `room` | 〃 |
| `rooms.pause` | `room` | 〃 Keeps the current scene for the room's `pause_for`. |
| `rooms.resume` | `room` | 〃 |
| `rooms.set_mode` | `room`, `mode` | 〃 `null` returns to the schedule. |
| `preview.simulate` | `minute`, `lux`, `occupied`, `day` | How every room would respond, without touching a lamp. Only the asking screen gets the answer. |

Room requests return once the broker has the intent. Their effect arrives through
the feed, as a `room` change and the lamps' own reports. All `rooms.*` methods
accept an optional unique `correlation_id` string (1 to 128 characters). This
travels with the MQTT intent so a screen can find its recorded decision.

## Read history

The same session can read [local history](history.md) when `history.api` is
explicitly enabled. Every connected screen can then see activity patterns.
The history methods return summaries. Raw packets, error text, the database
path, deletion and replay export stay on the engine. A new event becomes
visible after the next batch commits.

| Method | Params | Result |
| --- | --- | --- |
| `history.events` | `start`, `end`, optional `room`, `after_id`, `limit` | Time-ordered summaries, 100 by default and at most 500. Pass `next_after_id` back as `after_id` until null. |
| `history.snapshot` | `at`, optional `room` | Last known status by room and device name, plus `last_gap`. Use the live floor plan for geometry. |
| `history.explain` | `event_id` | Related events in the same room, including a matching Hue echo when available |
| `history.statistics` | `start`, `end`, optional `room`, `within_seconds` | Counts by room and local ISO week, with a default return window of 20 seconds |

Supply ISO timestamps with UTC offsets. Intervals include `start` and exclude
`end`. The durable event ID survives restarts. Keep it separate from the live
`seq`. Reading past events has no effect on the live feed.

## Errors

Errors follow [Problem Details](https://www.rfc-editor.org/rfc/rfc9457) and carry a `code`.

| Code | When |
| --- | --- |
| `floorplan_rejected` | The plan would place a room or device where the home does not have it. `reason` says what to fix. |
| `room_not_found` | The configuration has no such room |
| `scene_not_found` | The room has no such scene |
| `mode_not_found` | The room has no such mode |
| `request_not_delivered` | The broker cannot be reached. Try again in a moment. |
| `history_unavailable` | History access is off or the engine's database is unavailable |
| `event_not_found` | The event is unknown or has expired |
| `invalid_history_range` | The end of the range must be later than its start |

## The floor plan file

The plan lives in its own file, `floorplan.yaml`, so the API never rewrites your
configuration. Every change replaces the file in one step.

```yaml
rooms:
  hallway:
    name: Flur
    corridor: true
    outline: [[0.0, 0.0], [1.5, 0.0], [1.5, 4.0], [0.0, 4.0]]
    lamps:
      ceiling: {at: [0.75, 2.0, 2.4], facing: 0.0, fixture: ceiling}
    sensors:
      door: {at: [0.2, 3.8, 2.2], facing: 180.0}
  storage:
    name: Abstellkammer
    extra: true
    outline: [[1.5, 0.0], [3.0, 0.0], [3.0, 1.0]]
```

Coordinates are metres. `x` grows to the right and `y` downwards, `at` adds the
height above the floor, and `facing` is in degrees clockwise from the top of the
plan. A room needs at least three corners. Rooms of the configuration may only
hold their own lamps and sensors, each once. A room marked `extra` was added by
hand and holds none.

## Clients

The TypeScript client in [frontend/api](../frontend/api) is generated from the
server with [fastapi-canon](https://github.com/mathisarends/fastapi-canon):

```ts
import { createClient } from "@circadia/api";

const api = createClient({ baseUrl: location.origin });
await using changes = await api.home.changed();
const home = await api.home.snapshot();
for await (const change of changes) {
  if (change.seq > home.seq) console.log(change.seq, change.type);
}
```

The stream is open once `api.home.changed()` resolves, so the snapshot read after it
misses nothing. Leaving the scope closes the stream. The loop throws when the
connection drops or when more than 100 changes wait for the screen. Then open the
stream and read the snapshot again.

After changing a method or contract, regenerate the client and the contracts in
[contracts](../contracts) and commit them together. CI fails when they drift.

```sh
uv run --locked fastapi-canon generate
```

The frontend links the generated package as an npm workspace. Its dev and build
scripts compile the SDK before starting Vite. The simulator proxies requests to
port 8765. For the live API, proxy `/api` to port 8780 with WebSocket support.

## Docker

The `api` profile runs the API next to the engine. The configuration stays
read-only; the floor plan goes to `CIRCADIA_API_DATA_DIR`, by default
`local/api`, which must be writable by the container's user `10001`.

```sh
mkdir -p local/api && sudo chown 10001:10001 local/api
docker run --rm -it -v "$PWD/local:/secret" --entrypoint mosquitto_passwd eclipse-mosquitto:2 /secret/mosquitto.passwd circadia-api
docker compose --profile api up -d --build api
```

Set `CIRCADIA_API_MQTT_PASSWORD`, `HUE_BRIDGE_IP` and `HUE_APP_KEY` in `.env`.
The API binds to loopback. Set `CIRCADIA_API_BIND` to the Pi's address to reach it
from other devices on your network.

The broker user `circadia-api` needs the rights in [the supplied ACL](../deploy/mosquitto.acl).
The API connects with the client IDs `circadia-api` for Zigbee2MQTT and
`circadia-api-rooms` for the room states, so it never takes over the engine's connections.

## Layers

The server has its own layers. The domain knows the plan and the device
statuses. The application keeps one view of the home for all screens and checks
every change before it is saved and shown. Adapters fill the view from Hue,
Zigbee2MQTT and MQTT and store the plan. The presentation layer defines the HTTP and WebSocket contracts.

| Path | Layer | Purpose |
| --- | --- | --- |
| [floorplan.py](../server/src/server/domain/floorplan.py), [status.py](../server/src/server/domain/status.py) | Domain | The plan and its rules; what lamps, sensors and rooms report |
| [home_view.py](../server/src/server/application/home_view.py) | Application | One live picture with numbered changes |
| [home_control.py](../server/src/server/application/home_control.py) | Application | Edit the plan, ask the engine for a scene or mode |
| [lamp_status.py](../server/src/server/infrastructure/lamp_status.py), [sensor_status.py](../server/src/server/infrastructure/sensor_status.py), [room_client.py](../server/src/server/infrastructure/room_client.py), [floorplan_file.py](../server/src/server/infrastructure/floorplan_file.py) | Adapters | Hue, Zigbee2MQTT, the engine's MQTT interface and the plan file |
| [presentation](../server/src/server/presentation), [app.py](../server/src/server/app.py) | API | Contracts, RPC channels and application composition with FastAPI Canon |
| [simulation](../server/src/server/features/simulation) | Feature | Shared use case for the WebSocket preview and the standalone dashboard |
