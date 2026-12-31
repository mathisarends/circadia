# Rooms and heating over MCP

The backend serves five tools over Streamable HTTP at
`http://127.0.0.1:8000/api/v1/mcp/`. The endpoint stays off until you set
at least one MCP token. The engine runs independently.

## Try room discovery

Run these commands in PowerShell from the repository root. The [example
home](../config/climate.yml) needs no hardware for the two list tools.

```powershell
$env:BACKEND_ENGINE_CONFIG = (Resolve-Path config/climate.yml).Path
$env:BACKEND_MCP_READ_TOKEN = uv run --locked python -c "import secrets; print(secrets.token_urlsafe(32))"
uv run --locked fastapi-canon serve
```

Connect with the header `Authorization: Bearer <token>`. Use separate random
values of at least 24 characters for each token, including timeline tokens.
Keep secrets out of configuration files and URLs.

| Backend variable | Permission |
| --- | --- |
| `BACKEND_MCP_READ_TOKEN` | List rooms and devices and read temperatures |
| `BACKEND_MCP_CONTROL_TOKEN` | Read and request temporary heating changes |

Keep the backend on loopback. The editor routes are unauthenticated. For
remote access expose only the MCP endpoint over HTTPS. Keep the editable
preview in a separate directory from the live home.

## Connect Cara

Copy the [bundle templates](../examples/cara/circadia/) into a new
`~/.cara/bundles/circadia` folder, removing the `.example` suffix from both
files. The bundle passes the bearer token through Cara's MCP client.

```powershell
$bundle = Join-Path $HOME ".cara/bundles/circadia"
New-Item -ItemType Directory -Path $bundle -ErrorAction Stop
Copy-Item examples/cara/circadia/bundle.yaml.example "$bundle/bundle.yaml"
Copy-Item examples/cara/circadia/plugin.py.example "$bundle/plugin.py"
```

Set `CIRCADIA_MCP_TOKEN` in Cara's environment to the chosen token.
`CIRCADIA_MCP_URL` optionally selects another trusted endpoint. Start Cara,
enable the `circadia` bundle and ask which rooms have heating.

## Read and control a running home

Point `BACKEND_ENGINE_CONFIG` at the engine's YAML file. Each tool reads it
again. Configure `MQTT_HOST`, `MQTT_PORT`, `MQTT_USERNAME` and `MQTT_PASSWORD`
for the backend. Create the `circadia-mcp` broker account with the
[example permissions](../deploy/mosquitto.acl). Allow writes only for rooms
you want to control. The timeline is optional.

| Tool | Result |
| --- | --- |
| `list_rooms()` | Room IDs, names, heating plans and room sensor availability |
| `list_devices(room?)` | Configured lamp, sensor and thermostat aliases for one room or all rooms |
| `get_temperature(room)` | Measurement and source, target in °C, heating mode, expiry and control flag |
| `set_temperature(room, temperature, duration)` | Publish an absolute target for a limited time |
| `reset_temperature(room)` | Release the remote request. Physical thermostat choices keep priority. |

Use the room ID from `list_rooms`. The room sensor takes precedence over
the newest online thermostat reading. Samples expire after 75 minutes.
Missing readings return `null`. Older engines only report the room update
time, so the exact sample time can be unknown.

For example, call `set_temperature` with
`{"room":"wohnzimmer","temperature":22.5,"duration":"45m"}`.
Use 5 to 30 °C in half-degree steps and a positive duration up to 24 hours.
The [heating API](home-context.md#heating) simulates writes by default.
Only `circadia run --control-heating` enables physical writes.

A receipt with `status: published` confirms sending to the broker.
Check the target and mode with `get_temperature` before retrying.
A repeat can extend the deadline. When `control` is false the target is
simulated. The actual temperature can take time to change.
