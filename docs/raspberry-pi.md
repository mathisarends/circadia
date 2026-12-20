# Set it up on a Raspberry Pi

These steps use Docker Compose on Linux and were written with a Pi called `jarvis` in mind. You start with simulated lights and add the hardware once that works. Everything specific to your home goes into `.env` and `local/`, which Git ignores. If you already have a broker and Zigbee2MQTT, you can [run the engine on its own](docker.md) without cloning the repository.

## 1. Prepare the local files

```sh
mkdir -p local/zigbee2mqtt local/home
cp .env.example .env
chmod 600 .env
cp config/circadia.yml local/home/
```

Put your own devices in `local/home/circadia.yml` and set `CIRCADIA_CONFIG_DIR=./local/home` in `.env`. If you already have MQTT, Zigbee2MQTT and Hue running, you can skip copying the example and [generate the file](configuration.md#generate-the-file) instead. If you only want to look around first, you can leave everything as it is.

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

This runs the engine image from the latest [release](https://github.com/mathisarends/circadia/releases).
Set `CIRCADIA_VERSION` in `.env`, for example to `0.2.0`, to stay on one version.

```sh
docker compose up -d
docker compose logs -f ambient-engine
```

The broker is only reachable from the Pi itself. To let other machines connect, set `MQTT_BIND` to the Pi's LAN or Tailscale address. If you need both, add two explicit port bindings to the Compose configuration.

## 4. Add the Zigbee coordinator and Hue

Plug in the USB coordinator and copy the Zigbee2MQTT template. **Only do this during the first setup**, because the copied file will later hold your network key:

```sh
cp deploy/zigbee2mqtt.yml local/zigbee2mqtt/configuration.yaml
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
docker compose -f compose.yml -f compose.hardware.yml up -d
```

Zigbee2MQTT reaches the coordinator through a read-only view of the host's `/dev`, in which
it may only open USB serial devices. If you unplug the coordinator, the container keeps
restarting instead of giving up, and Zigbee2MQTT connects again within about a minute after
you plug it back in. Circadia takes over the sensors as soon as they report. If `dmesg` shows
`error -71` for the coordinator, the stick itself hangs; unplug it for a few seconds.

To update later, change `CIRCADIA_VERSION`, run `git pull` for the Compose files and repeat
this command. With `latest`, run `docker compose pull` first. Add `--build` to run the code
of your checkout instead of a release.

## 5. Pair the sensors

Open the network for a limited time through `zigbee2mqtt/bridge/request/permit_join`. With the bundled access rules, the `zigbee2mqtt` user is the one allowed to publish there.

For each sensor model, record its inventory entry, availability and telemetry while you enter, sit still and leave. Check that the field names and lux units match your configuration. Once cleaned of private data, these recordings make good regression test fixtures.

> [!IMPORTANT]
> After pairing, back up all of `local/zigbee2mqtt` somewhere safe. It contains your network key and the device database.

## 6. Take it for a walk

After pairing, you can import the inventory from the host with
`uv run --env-file .env circadia init --interactive --output local/discovered/circadia.yml`.
Review the draft, set `CIRCADIA_CONFIG_DIR=./local/discovered` in `.env` and
recreate the engine with the same Compose files. At dusk,
[calibrate daylight](configuration.md#calibrate-daylight) against that file.

Compose mounts the folder, so the engine adopts later changes to the file while it runs.
This includes lamps and sensors that you add with
[`circadia sync`](configuration.md#keep-up-with-your-hardware). Look for
`config_reloaded` in the logs.

Start with a single room:

1. Walk in. The light should come on. Measure the time from detected motion to light response; the target is 300 ms.
2. Sit still. With a presence sensor, the light should stay on.
3. Dim the light in the Hue app. `manual_override` should become `true` in the room's state topic.
4. Disconnect a presence sensor. The remaining motion detector should still light the room. Wait for fresh clear readings from all presence sensors before expecting automatic shutdown.
5. In a room with `transitions: {warn: 15s}`, sit still until the lamps dim. Move and check that the previous light returns, including a lamp you adjusted. Walk back in during the fade-out, then repeat after lights-out without a new lux reading. Both visits should light the room again.
6. Use `circadia explain <room>` to check the selected scene, mode, last daylight sample and missing sensors. Check that the actual lights match what the service believes. Watch at least one slow transition for false manual changes.
7. Test a seated person and a second person leaving. Record motion-to-light latency across multiple visits. Aim for 95% of responses within 300 ms, zero unexpected shutoffs, and two weeks without needing a switch. These are acceptance targets for a real installation.
8. Use the Hue app or remote to turn off all lights during a visit. Check that `explain` reports `manual_off`. Move again and confirm that the lamps stay dark. Leave for longer than `turn_off_after` and return to check that the current scene takes over.
9. With the room occupied, use a conventional wall switch and watch `unreachable_lights`. When the lamp reappears, check that the current lighting returns. Repeat after manually dimming one lamp and after a deliberate Hue off. Record any visible power-up flash or missed connectivity update.
10. Unplug the Zigbee coordinator for a few seconds and plug it back in. Within about a minute, `explain` should stop reporting `bridge_offline`, and the room should go dark after `turn_off_after` once you leave.
