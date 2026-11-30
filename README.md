# Circadia

**Lights that come on when you walk in, stay on while you're there, and suit the time of day.**

Circadia looks after the lights in a hallway, study and kitchen. It uses motion and presence sensors to work out whether someone is in the room, checks whether there is already enough daylight, and picks a scene from a daily schedule: bright and cool during the day, warm in the evening, barely there at night.

If you change a light yourself, Circadia backs off for a while. If a sensor drops out, it leaves the lights alone instead of guessing.

It's a small Python service that runs on your own network, with Zigbee sensors (through [Zigbee2MQTT](https://www.zigbee2mqtt.io/)) on one side and a Philips Hue Bridge on the other. You don't need any of that hardware to try it.

**Contents:** [Try it](#try-it-without-any-hardware) · [How it behaves](#how-it-behaves) · [Configuration](#make-it-yours) · [Running it](#run-it-against-a-broker) · [Raspberry Pi setup](#set-it-up-on-a-raspberry-pi) · [MQTT reference](#mqtt-reference) · [Development](#development)

## Try it without any hardware

You need [uv](https://docs.astral.sh/uv/), which takes care of Python 3.13 and the locked dependencies. From the project directory:

```sh
uv sync --locked
uv run circadia check
uv run circadia replay examples/hallway.jsonl
```

`check` validates the configuration. `replay` feeds a recorded visit to the hallway through the same decision logic the live service uses:

| Time | What happens |
| ---: | --- |
| 1 s | Someone walks in. The light comes on with the `day` scene. |
| 12 s | They move again, so the 30-second countdown starts over. |
| 42 s | No more movement. The light goes off. |

The clock is virtual, so you don't have to wait, and the timestamps in the output follow it. The lights are simulated and accept every command, so a replay can't show failed writes or manual changes made in the Hue app. The output is one JSON event per line, with a summary of the light commands at the end. Each light command has an `action` of `apply_scene` or `turn_off`.

Now start the same visit just before the 18:30 scene change and watch the light switch from `day` to `evening` while someone is in the room:

```sh
uv run circadia replay examples/hallway.jsonl --start 2026-11-29T18:29:45+01:00
```

You can write your own recordings, too. Each line is a JSON object with `at` (whole seconds, in order) and, if a message arrives at that moment, `topic` and `payload`. Add `"retained": true` to mark a retained message. A line with only `at` lets time pass.

## How it behaves

**Walking in.** Motion or presence turns the light on, unless the last known light level is at or above the room's daylight threshold. If there is no reading yet, the light comes on.

**Staying.** A presence sensor keeps the light on for as long as it detects someone, even if they are sitting still. The countdown can only start once every presence sensor in the room has sent a fresh report and none of them sees anyone. A room with only motion sensors counts from the last movement.

**As the day goes on.** If you're in the room when the schedule moves to the next scene, the light changes with it. Before the first entry of the day, the last scene from the previous day still applies.

**Changing a light yourself.** If you switch off, dim, change the color, or pick a scene yourself, your choice takes priority. In a room with presence sensors, Circadia switches off after confirmed vacancy and uses the current schedule on the next visit. In a motion-only room, send `clear_override` to resume automation. Circadia tracks the sensors throughout.

**When something goes offline.** If a sensor drops out, Circadia forgets that room's occupancy and cancels any pending switch-off. If the Zigbee bridge or the MQTT connection goes down, it does so for every room. Automation resumes once the bridge and all of the room's sensors are online again. How quickly an outage is noticed depends on the device and Zigbee2MQTT's availability settings.

**After a reconnect.** Old messages can't switch your lights: retained sensor readings and retained requests are ignored.

<details>
<summary><strong>How does it tell your changes from its own?</strong></summary>

After each write, Circadia compares incoming Hue updates with the values it just sent, for up to three seconds. An update that matches, even if it only contains some of the values, is treated as an echo. A different on/off state, brightness, color or color temperature counts as a manual change.

The time window and tolerances still need to be checked against the actual lights.

</details>

## Make it yours

The configuration is a single YAML file. The bundled [config/circadia.yaml](config/circadia.yaml) uses made-up device addresses and light IDs, so make a copy and fill in your own. A minimal setup looks like this:

```yaml
timezone: Europe/Berlin

defaults:
  timeout: 120            # seconds until lights-out
  override_timeout: 1800  # duration of a set_override request, in seconds
  daylight: 150           # lux at which the light no longer turns on

scenes:
  day: {brightness: 85, kelvin: 4500}      # brightness in percent
  evening: {brightness: 45, kelvin: 2700}

schedule:                 # local time, in quotes
  "06:30": day
  "18:30": evening

rooms:
  hallway:
    light: 00000000-0000-4000-8000-000000000001  # Hue light UUID
    timeout: 30           # rooms can override any of the defaults
    sensors:
      "0x0000000000000001": {role: motion, field: occupancy}
```

A few things to know:

- Identify sensors by their IEEE address, in lowercase and in quotes. You can rename devices in Zigbee2MQTT without touching this file.
- `role` is `motion` or `presence`. `field` is the boolean the device reports.
- Light level and battery are read from `illuminance` and `battery`. If your device uses other names, set `lux_field` and `battery_field`.
- Each sensor and each light can only belong to one room.

Check your file, then try it out. The global `--config` option goes before the command:

```sh
uv run circadia --config path/to/rooms.yaml check
uv run circadia --config path/to/rooms.yaml replay examples/hallway.jsonl
```

The example recording uses the hallway sensor address from the bundled configuration. Adapt it if you changed that address.

### Use an existing Hue scene

Put the Hue scene UUID in `hue_scene_id`. An external agent can edit this YAML directly. A room's `schedule` replaces the shared schedule for that room. Add the scene and room schedule to the existing sections as shown below.

```yaml
scenes:
  abendrot:
    hue_scene_id: 00000000-0000-4000-8000-000000000020  # replace with the scene UUID

rooms:
  study:
    schedule:
      "06:30": day
      "21:30": abendrot
      "23:00": night
```

Keep the room's sensor and light assignments in the same room entry. For multiple lights, supply their Hue light UUIDs as a `lights` list in place of `light`. The scene's targets must belong to that room.

While `circadia run` is active, it checks the file about once a second. Changes to scenes and schedules are validated together and take effect on the next automatic decision. A manual selection has priority. The service logs `config_reloaded` on success or `config_reload_rejected` when it keeps the last valid plan. Changes to room devices, timeouts, thresholds or timezone require a restart.

Publish updates by replacing the file atomically where possible. If Docker bind-mounts the configuration as an individual file, mount its directory for atomic replacement to be visible inside the container.

## Run it against a broker

If you already have an MQTT broker, you can run the service with simulated lights. It reacts to real messages but only logs what it would have done.

Copy `.env.example` to `.env`, set `MQTT_USERNAME` and `MQTT_PASSWORD`, then run:

```sh
uv run --env-file .env circadia run --simulate-lights
```

To control real lights, set `HUE_BRIDGE_IP` and `HUE_APP_KEY` as well and drop the flag:

```sh
uv run --env-file .env circadia run
```

The broker defaults to `localhost:1883`. Set `MQTT_HOST` and `MQTT_PORT` if yours is elsewhere.

## Set it up on a Raspberry Pi

These steps use Docker Compose on Linux and were written with a Pi called `jarvis` in mind. You start with simulated lights and add the hardware once that works. Everything specific to your home goes into `.env` and `local/`, which Git ignores.

### 1. Prepare the local files

```sh
mkdir -p local/zigbee2mqtt
cp .env.example .env
chmod 600 .env
cp config/circadia.yaml local/rooms.yaml
```

Put your own devices in `local/rooms.yaml` and set `CIRCADIA_CONFIG=./local/rooms.yaml` in `.env`. If you only want to look around first, you can leave both as they are.

### 2. Create the MQTT users

Each command asks for a password. The usernames must match the [access rules](deploy/mosquitto.acl). The `jarvis` user is optional and lets another client read room states and send requests.

```sh
docker run --rm -it -v "$PWD/local:/secret" --entrypoint mosquitto_passwd eclipse-mosquitto:2 -c /secret/mosquitto.passwd circadia
docker run --rm -it -v "$PWD/local:/secret" --entrypoint mosquitto_passwd eclipse-mosquitto:2 /secret/mosquitto.passwd zigbee2mqtt
docker run --rm -it -v "$PWD/local:/secret" --entrypoint mosquitto_passwd eclipse-mosquitto:2 /secret/mosquitto.passwd jarvis
sudo chown 1883:1883 local/mosquitto.passwd
sudo chmod 600 local/mosquitto.passwd
```

> [!WARNING]
> The `-c` in the first command creates a new file and **overwrites an existing one**. Leave it out when you change a password later.

In `.env`, set `MQTT_PASSWORD` to the `circadia` password and `ZIGBEE_MQTT_PASSWORD` to the `zigbee2mqtt` password.

### 3. Start with simulated lights

```sh
docker compose up -d --build
docker compose logs -f ambient-engine
```

The broker is only reachable from the Pi itself. To let other machines connect, set `MQTT_BIND` to the Pi's LAN or Tailscale address. If you need both, add two explicit port bindings to the Compose configuration.

### 4. Add the Zigbee coordinator and Hue

Plug in the USB coordinator and copy the Zigbee2MQTT template. **Only do this during the first setup**, because the copied file will later hold your network key:

```sh
cp deploy/zigbee2mqtt.yaml local/zigbee2mqtt/configuration.yaml
```

Then fill in the rest of `.env`:

| Variable | Value |
| --- | --- |
| `ZIGBEE_DEVICE` | The coordinator's stable path under `/dev/serial/by-id/` |
| `ZIGBEE_ADAPTER` | The driver type for your coordinator model |
| `HUE_BRIDGE_IP` | The address of your Hue Bridge |
| `HUE_APP_KEY` | Your Hue application key |

Start the full stack. From here on, Circadia controls real lights:

```sh
docker compose -f compose.yaml -f compose.hardware.yaml up -d --build
```

### 5. Pair the sensors

Open the network for a limited time through `zigbee2mqtt/bridge/request/permit_join`. With the bundled access rules, the `zigbee2mqtt` user is the one allowed to publish there.

For each sensor model, record its inventory entry, availability and telemetry while you enter, sit still and leave. Check that the field names and lux units match your configuration. Once cleaned of private data, these recordings make good regression test fixtures.

> [!IMPORTANT]
> After pairing, back up all of `local/zigbee2mqtt` somewhere safe. It contains your network key and the device database.

### 6. Take it for a walk

Start with a single room:

1. Walk in. The light should come on. Measure the time from detected motion to light response; the target is 300 ms.
2. Sit still. With a presence sensor, the light should stay on.
3. Dim the light in the Hue app. `manual_override` should become `true` in the room's state topic.
4. Take a sensor offline while the countdown is running. The light should stay on, and automation should only resume after fresh sensor data.

## MQTT reference

### What Circadia listens to

| Topic | Message |
| --- | --- |
| `zigbee2mqtt/bridge/devices` | Device list with `ieee_address` and `friendly_name` |
| `zigbee2mqtt/bridge/state` | `{"state":"online"}` or `{"state":"offline"}` |
| `zigbee2mqtt/<name>/availability` | `{"state":"online"}` or `{"state":"offline"}` |
| `zigbee2mqtt/<name>` | Live sensor data, such as `{"occupancy":true,"illuminance":24}` |
| `circadia/rooms/<room>/intent` | A request from you or another client, sent without retain |

### What you can ask for

| Intent | Effect |
| --- | --- |
| `{"action":"scene","scene":"evening"}` | Apply a scene now as a manual choice, even in daylight |
| `{"action":"set_override"}` | Pause automatic scene changes in the room for the configured duration |
| `{"action":"clear_override"}` | Resume automatic scene changes early |

Scenes must exist in the configuration. A scene request requires the Zigbee bridge and all of the room's sensors to be online. Writes to Hue also require a connected Hue event stream.

### What Circadia publishes

| Topic | Message |
| --- | --- |
| `circadia/status` | Retained `online` once connected and subscribed, otherwise `offline` (also the Last Will) |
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

### Logs

The service writes its events and diagnostics to stdout as JSON lines, and Compose rotates them. To save them for a closer look:

```sh
docker compose logs --no-log-prefix ambient-engine > local/events.jsonl
```

## Development

### How it fits together

```mermaid
flowchart LR
    sensors[Zigbee sensors] --> z2m[Zigbee2MQTT]
    z2m --> mqtt[MQTT broker]
    mqtt <--> circadia[Circadia]
    circadia <--> hue[Hue Bridge]
    hue <--> lights[Lights]
```

The heart of the project is one synchronous function, `decide`, in [domain.py](circadia/domain.py). Given the current state, an event, the elapsed time and the local time, it returns the next state and, if needed, an `ApplyScene` or `TurnOff` command. The MQTT adapter processes queued messages before emitting a `TickEvent` to check deadlines. It keeps emitting ticks every half second while idle. Replay uses a virtual clock to check the same deadlines without waiting.

Around it, [application.py](circadia/application.py) handles one event at a time per room and only records a light as changed after the write succeeds. Zigbee2MQTT, MQTT (aiomqtt) and Hue (hueify) live in [adapters](circadia/adapters), and Dishka wires everything together. Their stand-ins for running without hardware live in [simulation](circadia/simulation). [runtime.py](circadia/runtime.py) runs the live service, and [replay.py](circadia/replay.py) plays a trace in the simulated world.

### Checks

```sh
uv run ruff format --check .
uv run ruff check .
uv run smelt check --fail-on warning
uv run ty check
uv run pylint circadia
uv run pytest --cov=circadia --cov-report=term-missing
uv build
```

Smelt checks the dependency direction between Circadia's layers, along with
code smells and test assertions. The rules live in [smelt.yml](smelt.yml).
Run `uv run --locked smelt skill install` once per checkout to install the Codex
skill and its offline rule reference. After upgrading Smelt, repeat with
`--force` to refresh the installed skill.

The integration test starts its own temporary broker on loopback. It uses Mosquitto if it's installed and aMQTT from the dev dependencies otherwise.

GitHub Actions runs these checks against the lockfile and with Mosquitto, then builds the container image and starts it to validate the configuration. Pairing, feedback from physical Hue lights and end-to-end latency can only be verified on real hardware.
