# Circadia

**Presence-aware lighting that follows the time of day.**

Circadia is a small Python service for your home network. It reads Zigbee motion and presence sensors through [Zigbee2MQTT](https://www.zigbee2mqtt.io/), with [z2mify](https://github.com/mathisarends/z2mify), and controls Philips Hue lights. When you enter a room that isn't bright enough, it turns on the scene scheduled for that time of day. When you leave, it turns the lights off.

## How it works

```mermaid
flowchart LR
    sensors[Zigbee sensors] --> z2m[Zigbee2MQTT]
    z2m --> mqtt[MQTT broker]
    mqtt <--> circadia[Circadia]
    circadia <--> hue[Hue Bridge]
    hue <--> lights[Lights]
```

| When | Circadia |
| --- | --- |
| Someone enters | Turns on the scheduled scene, unless the measured light level is at or above the daylight threshold. |
| Someone stays | Keeps the light on while a presence sensor detects them. With motion sensors only, each movement restarts the countdown. |
| The schedule changes | Switches a lit, occupied room to the next scene. |
| The room is empty | Turns the light off after a timeout. |
| You change a light yourself | Keeps your choice. With presence sensors, automation resumes once the room has been empty for the timeout. With motion sensors only, it resumes when you send `clear_override` over MQTT. |
| A sensor or the Zigbee bridge goes offline | Leaves the lights alone until the bridge and all of the room's sensors are back online. A light that is still on then gets a new countdown in a motion-only room. Presence sensors must first report that nobody is there. |
| You light a room known to be empty | With presence sensors, turns it off after the room's timeout or `override_timeout`, whichever is longer. With motion sensors only, keeps it on until `clear_override`. |

The rules live in one synchronous function, `decide` in [domain.py](circadia/domain.py): current state and event in, next state and light command out. The live service and the offline replay both use it.

## Try it without hardware

You need [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/mathisarends/circadia.git
cd circadia
uv sync --locked
uv run circadia replay examples/hallway.jsonl
```

This replays a hallway visit with simulated lights and a virtual clock. The light turns on when someone enters at 1 s, stays on when they move again at 12 s, and turns off 30 seconds later. Use `--start` to run it at another time of day, or [write your own recording](docs/replay.md).

## Configure your rooms

Copy [config/circadia.yaml](config/circadia.yaml) and fill in your sensor addresses and Hue light IDs. A minimal setup:

```yaml
timezone: Europe/Berlin

scenes:
  day: {brightness: 85, kelvin: 4500}
  evening: {brightness: 45, kelvin: 2700}

schedule:
  "06:30": day
  "18:30": evening

rooms:
  hallway:
    light: 00000000-0000-4000-8000-000000000001  # Hue light UUID
    timeout: 30                                  # seconds until lights-out
    sensors:
      "0x0000000000000001": {role: motion, field: occupancy}
```

Validate it with `uv run circadia --config path/to/rooms.yaml check`. Room schedules, native Hue scenes and live reload are covered in the [configuration guide](docs/configuration.md).

## Run it

Copy `.env.example` to `.env` and set `MQTT_USERNAME` and `MQTT_PASSWORD`. The broker defaults to `localhost:1883`; set `MQTT_HOST` and `MQTT_PORT` to change it. Start with simulated lights:

```sh
uv run --env-file .env circadia --config path/to/rooms.yaml run --simulate-lights
```

To control real lights, also set `HUE_BRIDGE_IP` and `HUE_APP_KEY` and drop `--simulate-lights`.

For a full setup with Docker Compose, follow the [Raspberry Pi guide](docs/raspberry-pi.md). To read room states or send requests from another client, see the [MQTT reference](docs/mqtt.md).

> [!NOTE]
> Manual-change detection and response times still need to be verified on physical lights.

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
