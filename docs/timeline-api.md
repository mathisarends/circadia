# Timeline API

The [recorder](timeline.md) and home automations run without the backend or a connected client. HTTP readers open SQLite in read-only mode on the same host. Give the API access to the database and its WAL files. A separate, optional MQTT connection handles room commands.

For individual presence, room history and external observations, see [private presence history](people.md).
For current tracks, volume changes and group sessions, see [Sonos playback](playback.md).

## Read a recording

Try the kitchen [example](timeline.md#try-a-visit-without-hardware) first. From the repository root, set these variables and run the [backend](../backend/README.md).

```sh
export BACKEND_TIMELINE="$PWD/kitchen.db"
export BACKEND_TIMELINE_READ_TOKEN="$(uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run --locked uvicorn backend.main:app
```

For the live home, point `BACKEND_TIMELINE` at the engine's `CIRCADIA_TIMELINE`. Give each permission its own unpredictable bearer token of at least 24 characters. Unset permissions deny all requests. Use the Authorization header. Keep tokens out of URLs, logs and committed files.

Keep the backend bound to loopback. The editor and simulation routes have no login. Leave `BACKEND_HOME_DIRECTORY` pointing to a separate sandbox. Only expose the required timeline routes through an authenticated TLS endpoint for remote access.

```sh
api=http://127.0.0.1:8000/api/v1/timeline
curl -H "Authorization: Bearer $BACKEND_TIMELINE_READ_TOKEN" "$api/state"
curl -H "Authorization: Bearer $BACKEND_TIMELINE_READ_TOKEN" "$api/events?after=0&room=kitchen&limit=10"
curl -H "Authorization: Bearer $BACKEND_TIMELINE_READ_TOKEN" "$api/periods?metric=room.visit"
```

| GET route | Result |
| --- | --- |
| `/state` | Rooms, recording status, last update and cursor in one snapshot. Optionally select a `room`. |
| `/events` | Recorded entries in sequence order. Select an event `kind`, e.g. `light.changed`. |
| `/periods` | Whole overlapping time spans, newest first. Select a `metric` or skip rows with `offset`. |

For both histories, filter by `room`, `device`, `since` (inclusive) and `until` (exclusive) using ISO timestamps with offsets. The window uses observation time. Pages default to 100 entries with a maximum of 500. The [OpenAPI contract](../schema/openapi.json) describes all fields. Unknown values can be null. Check freshness before acting on a snapshot.

## Python client

Install the [standalone package](../client/pyproject.toml) with `uv add ./client` from your own project, using the path to this checkout's client folder. It only needs HTTP and validation libraries. Supply the reader token through your own secret store.

```python
import asyncio
import os

from circadia_client import AuthContext, CircadiaClient, ClientAuth, Metric


async def credentials(context: AuthContext) -> dict[str, str]:
    return {"Authorization": f"Bearer {os.environ['CIRCADIA_READER_TOKEN']}"}


async def main():
    auth = ClientAuth(get_credentials=credentials)
    async with CircadiaClient("http://127.0.0.1:8000", auth=auth) as client:
        home = await client.timeline.state()
        visits = await client.timeline.periods(metric=Metric.ROOM_VISIT, limit=5)
        changes = await client.timeline.events(after=home.cursor)
        print(home.status, visits, changes.events)


asyncio.run(main())
```

Clients that support token rotation can supply an async `on_credentials_expired` callback to `ClientAuth`. After a 401, load a replacement from your secret store and return true to retry a read once. The SDK raises `TimelineUnauthenticatedError` on a rejected write and leaves the decision to resubmit to the caller. A 403 raises `TimelineForbiddenError` without renewal. Keep separate clients for separate permissions.

The Python SDK is generated from the timeline endpoints in the shared OpenAPI contract. Run `uv run --locked fastapi-canon generate` at the repository root after changing endpoints. The generator verifies the files in `client/src/circadia_client`. CI builds the package and exercises the installed client against the ASGI app.

## Follow changes

1. Read `/state` for current context. Save its `cursor`. To read all retained history, start at zero instead.
2. Fetch `/events?after=<cursor>` with the same filters each time. Process entries idempotently by event ID. Commit the returned cursor after processing the page, even if it is empty. Continue while `has_more` is true.
3. If the previous cursor is below `discarded_through`, retention has removed history. Refresh current state and mark the gap. A lower server cursor can indicate a replaced database. Start again when changing databases or filters.
4. Repeat periodically and after reconnect. To receive notifications sooner, set `CIRCADIA_PUBLISH_EVENTS=true` on the recording engine and subscribe to `circadia/events`. Each message is one committed entry. Duplicates, missed messages and delayed observations are possible. Use HTTP to advance the durable cursor.

There is no retained replay on the MQTT topic. The publisher skips notifications when disconnected or overloaded. Give readers only the required subscription. The [example ACL](../deploy/mosquitto.acl) includes separate reader and publisher accounts.

## Send a room command

Set `BACKEND_ENGINE_CONFIG` to the live engine YAML file, `BACKEND_TIMELINE_CONTROL_TOKEN` to a separate secret and `MQTT_HOST`, `MQTT_PORT`, `MQTT_USERNAME` and `MQTT_PASSWORD` for the broker. Keep control credentials away from read-only clients. This example can turn off real lights.

```sh
curl -H "Authorization: Bearer $BACKEND_TIMELINE_CONTROL_TOKEN" \
  -H 'Content-Type: application/json' -d '{"action":"off"}' "$api/rooms/hallway/intent"
```

The backend validates the [intent](mqtt.md#what-you-can-ask-for) against the configuration and publishes once without retain. A `202` response contains a `correlationId`, generated if omitted. It acknowledges publication. The engine can still be offline or decline the request. Follow `intent.received` and subsequent changes by `correlation_id` for evidence of the outcome. A correlation ID does not deduplicate commands.

The Canon gates check the bearer token before passing a request to the handler. Missing or unknown credentials return 401 with a Bearer challenge. A valid token with the wrong permission returns 403. Invalid filters or requests return 422. Unavailable storage, missing configuration or broker errors return 503.
