# Backend

The API behind the [frontend](../frontend/README.md), built on
[fastapi-canon](https://github.com/mathisarends/fastapi-canon). It edits a home's YAML files
and simulates its lamps, sensors and people. The optional [timeline API](../docs/timeline-api.md)
reads recordings and sends real room commands.

## Run it

From the repository root:

```sh
uv run --locked fastapi-canon serve
```

For development, run `npm run dev:backend` in `frontend`. It restarts the server when Python files
change. On Windows, redirecting its output to a file can stall the restart.

The first start copies a [sample home](src/backend/features/home/infrastructure/sample) to
`local/simulated-home`, which Git ignores. Delete that folder to start over.

| Variable | Default |
| --- | --- |
| `BACKEND_HOME_DIRECTORY` | `local/simulated-home`, relative to the current folder |
| `BACKEND_FRONTEND_BASE_URL` | `http://localhost:5173`, the only origin a browser may connect from |
| `BACKEND_LOG_LEVEL` | `INFO` |
| `BACKEND_LIVE_CLIMATE` | `false` |

Logs go to stderr. The check of the home files appears only when it fails or is slow.

`BACKEND_LIVE_CLIMATE=true` reads climate reports from the running engine every 30 seconds. It
needs the same home and MQTT credentials as the engine.

Bind to `127.0.0.1`. The [timeline](../docs/timeline-api.md#read-a-recording)
and [MCP](../docs/mcp.md) endpoints require separate tokens.
Keep the editable preview separate from the live configuration.

## The files of a home

You, an agent and the app can all edit these files. An open app shows an edit within a second. An
invalid edit is logged with its line and the last valid home stays.

| File | Content |
| --- | --- |
| `circadia.yml` | The [engine configuration](../docs/configuration.md): phases, light, sensors of each room |
| `floorplan.yml` | Where rooms, doors and devices are. Only the picture depends on it. |
| `devices.json` | The sensors that Zigbee2MQTT found |

Hue owns the lamps, their names and their rooms. Renaming a room does not rename it in Hue.

## The live socket

The app opens one WebSocket, `/api/v1/live`.

| Call | Purpose |
| --- | --- |
| `home.watch` | Sends the home, then each change of it, a lamp or a sensor |
| `home.change` | Saves changed rooms, phases or doors, or refuses with a reason |
| `preview.hold` | Keeps the automation away from a room until the stream or the connection ends |
| `preview.show` | Sets lamps of a held room |

`GET /api/v1/home` returns the home once. The routes below `/api/v1/simulation` play the outside
world, such as a lamp switched in the Hue app. Try them at `/docs`.

## Where things live

`src/backend/app.py` assembles the features. [smelt.yml](smelt.yml) checks their layers and
[fastapi-canon.toml](../fastapi-canon.toml) where each part lives. Tests mirror the source folders.
Fakes for ports live in `tests/support/doubles`.

## Change the API

Regenerate the contracts in [`schema`](../schema) and the TypeScript client, and commit them with
the code. Then run the [checks](../CONTRIBUTING.md#checks).

```sh
uv run --locked fastapi-canon generate
```
