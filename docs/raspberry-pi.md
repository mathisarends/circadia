# Set it up on a Raspberry Pi

These steps use Docker Compose on Linux and were written with a Pi called `jarvis` in mind. You start with simulated lights and add the hardware once that works. Everything specific to your home goes into `.env` and `local/`, which Git ignores.

## 1. Prepare the local files

```sh
mkdir -p local/zigbee2mqtt
cp .env.example .env
chmod 600 .env
cp config/circadia.yaml local/rooms.yaml
```

Put your own devices in `local/rooms.yaml` and set `CIRCADIA_CONFIG=./local/rooms.yaml` in `.env`. If you only want to look around first, you can leave both as they are.

## 2. Create the MQTT users

Each command asks for a password. The usernames must match the [access rules](../deploy/mosquitto.acl). The `jarvis` user is optional and lets another client read room states and send requests.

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

## 3. Start with simulated lights

```sh
docker compose up -d --build
docker compose logs -f ambient-engine
```

The broker is only reachable from the Pi itself. To let other machines connect, set `MQTT_BIND` to the Pi's LAN or Tailscale address. If you need both, add two explicit port bindings to the Compose configuration.

## 4. Add the Zigbee coordinator and Hue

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

## 5. Pair the sensors

Open the network for a limited time through `zigbee2mqtt/bridge/request/permit_join`. With the bundled access rules, the `zigbee2mqtt` user is the one allowed to publish there.

For each sensor model, record its inventory entry, availability and telemetry while you enter, sit still and leave. Check that the field names and lux units match your configuration. Once cleaned of private data, these recordings make good regression test fixtures.

> [!IMPORTANT]
> After pairing, back up all of `local/zigbee2mqtt` somewhere safe. It contains your network key and the device database.

## 6. Take it for a walk

Start with a single room:

1. Walk in. The light should come on. Measure the time from detected motion to light response; the target is 300 ms.
2. Sit still. With a presence sensor, the light should stay on.
3. Dim the light in the Hue app. `manual_override` should become `true` in the room's state topic.
4. Take a sensor offline while the countdown is running. The light should stay on, and automation should only resume once the sensor is back: after a new countdown in a motion-only room, otherwise after fresh presence data.
