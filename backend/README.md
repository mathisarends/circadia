# Backend

The API behind the [frontend](../frontend/README.md). It reads and edits the YAML files of a home
and reports live what happens in it. The preview simulates lamps, sensors and people. The optional
[timeline API](../docs/timeline-api.md) can read recordings and send real room commands. The structure follows feature slices on
[fastapi-canon](https://github.com/mathisarends/fastapi-canon).

## Run it

Run this from the repository root.

```sh
uv run --locked fastapi-canon serve
```

For development, run `npm run dev:backend` in `frontend`. It adds `--reload` so Python
edits restart the server. It pings the live socket every five seconds, waits up to five
seconds for a pong and gives open connections ten seconds to finish on shutdown.
The frontend reconnects after a restart. Home file edits need no restart.
On Windows, keep the command's output in the terminal. Redirecting it to a file
can stall the restart.

The first start copies a [sample home](src/backend/features/home/infrastructure/sample) to
`local/simulated-home`, which Git ignores. Delete that folder to start over.

| Variable | Default |
| --- | --- |
| `BACKEND_HOME_DIRECTORY` | `local/simulated-home`, relative to the current folder |
| `BACKEND_FRONTEND_BASE_URL` | `http://localhost:5173`, the only origin a browser may connect from |
| `BACKEND_LOG_LEVEL` | `INFO` |
| `BACKEND_LIVE_CLIMATE` | `false` |

Logs go to stderr. The check of the home files every second appears only when it fails or takes
a second or longer. Every live climate run is logged, as a warning if it takes that long, for
example because the engine does not answer.

If a setting is invalid, `fastapi-canon serve` names the field without printing its value.
For example, `EnvSettings.frontend_base_url` refers to `BACKEND_FRONTEND_BASE_URL`.

Set `BACKEND_LIVE_CLIMATE=true` to read live climate reports from the running
engine every 30 seconds. Configure the same home and MQTT credentials as the
engine. The room labels show live readings alongside the scheduled temperature.
Playback only changes the preview. Unavailable readings disappear.

Keep the backend on `127.0.0.1`. Only the timeline routes require tokens.
Use a [separate bearer token](../docs/timeline-api.md#read-a-recording) for each permission.
Keep the editable preview separate from the live engine configuration.

## The files of a home

The preview uses YAML. You, an agent and the app can all edit these files, and an open app shows an
edit within a second. An invalid edit is logged with its line and the last valid home stays.

| File | Content |
| --- | --- |
| `circadia.yml` | The [engine configuration](../docs/configuration.md): phases, light, sensors of each room |
| `floorplan.yml` | Where rooms, doors and devices are. Only the picture depends on it. |
| `devices.json` | The sensors that Zigbee2MQTT found |

Hue owns the lamps, their names and their rooms. The app never adds a device: it offers what was
found but not placed yet. Renaming a room changes its name in Circadia, not in Hue.

## The live socket

The app opens one WebSocket, `/api/v1/live`.

| Call | Purpose |
| --- | --- |
| `home.watch` | Sends the whole home first, then each change of the home, a lamp or a sensor |
| `home.change` | Saves changed rooms, phases or doors, or refuses with a reason |
| `preview.hold` | Keeps the automation away from a room until the stream or the connection ends |
| `preview.show` | Sets lamps of a held room |

`GET /api/v1/home` returns the home once. The routes below `/api/v1/simulation` play the outside
world. For example, one switches a lamp as the Hue app would. Try them at `/docs`.

## Where things live

| Path in `src/backend` | Purpose |
| --- | --- |
| `app.py` | Assembles the features into one FastAPI app |
| `features/home/domain` | The home, its light over the day and its rules |
| `features/home/application` | The live home, previews and the ports they need |
| `features/home/infrastructure` | The YAML files and the simulated house |
| `features/home/presentation` | Socket, routes, background jobs, wire models and error mappings |
| `presentation` | The base class of all wire models, with camelCase names |

[smelt.yml](smelt.yml) checks the layers, [fastapi-canon.toml](../fastapi-canon.toml) where each part
of a feature lives. Tests mirror the source folders, and fakes for ports live in
`tests/support/doubles`.

## Change the API

Regenerate the contracts in [`schema`](../schema) and the TypeScript client of the frontend, and
commit them with the code.

```sh
uv run --locked fastapi-canon check composition --fail-on warning --require-complete
uv run --locked fastapi-canon check errors
uv run --locked fastapi-canon check structure --require-complete
uv run --locked fastapi-canon generate
```
