# Run a release with Docker

Each [release](https://github.com/mathisarends/circadia/releases) publishes
`ghcr.io/mathisarends/circadia-engine` for `linux/amd64` and `linux/arm64`.
You can run it on a 64-bit Raspberry Pi with only Docker installed.

A tag such as `0.2.0` always stays the same release. `0.2` follows its fixes and `latest`
the newest release. For the lights in your home, name the full version, so that an update
only happens when you decide on it.

## Set up the engine

This runs the engine next to an MQTT broker and [Zigbee2MQTT](https://www.zigbee2mqtt.io/)
that you already have. To set those up as well, follow the
[Raspberry Pi guide](raspberry-pi.md).

Create a folder with a `home` folder in it and add two files. The first is `.env`, which
you should keep private with `chmod 600 .env`:

```sh
MQTT_HOST=192.168.1.10
MQTT_USERNAME=circadia
MQTT_PASSWORD=
HUE_BRIDGE_IP=
HUE_APP_KEY=
```

Inside a container `localhost` is the container itself, so give `MQTT_HOST` the address
of the broker's machine. The second file is `compose.yml`:

```yaml
services:
  circadia:
    image: ghcr.io/mathisarends/circadia-engine:0.2.0
    command: ["run"]
    restart: unless-stopped
    read_only: true
    security_opt: [no-new-privileges:true]
    cap_drop: [ALL]
    env_file: .env
    volumes:
      - ./home:/app/config:ro
```

Let Circadia draft your rooms from Hue and Zigbee2MQTT, then review `home/circadia.yml`.
The [configuration guide](configuration.md) explains every entry.

```sh
docker compose run --rm -T circadia init > home/circadia.yml
docker compose run --rm circadia check
```

Start the service. From here on it controls real lights. To only log what it would do,
set `command: ["run", "--simulate-lights"]` first.

```sh
docker compose up -d
docker compose logs -f
```

## Keep Zigbee2MQTT running when the coordinator is unplugged

While Zigbee2MQTT is offline, Circadia leaves every light as it is. If Zigbee2MQTT gets the
coordinator through a `devices:` entry, it stops when the stick is unplugged, and Docker
cannot start it again until someone does it by hand. Give it a read-only view of the host's
`/dev` instead, so that it keeps retrying until the stick is back:

```yaml
  zigbee2mqtt:
    restart: unless-stopped
    device_cgroup_rules:
      - "c 166:* rmw"
      - "c 188:* rmw"
    environment:
      ZIGBEE2MQTT_CONFIG_SERIAL_PORT: /host/dev/serial/by-id/usb-your-coordinator
    volumes:
      - /dev:/host/dev:ro
```

The two rules only let it open USB serial devices, `ttyACM*` and `ttyUSB*`.

## See which version runs

```sh
docker compose exec circadia circadia --version
```

## Update or go back

Read the [release notes](https://github.com/mathisarends/circadia/releases), change the
version in `compose.yml` and check your file with the new version before you switch:

```sh
docker compose run --rm circadia check
docker compose up -d
```

If something is wrong, put the previous version back and run `docker compose up -d` again.

## With a checkout of the repository

The [Compose files](../compose.yml) in the repository use the same engine image. Set
`CIRCADIA_VERSION` in `.env` to choose the release. To run your own changes instead, add
`--build`:

```sh
docker compose up -d --build
```

The default image includes both FRITZ!Box and Sonos support. To build a local
image without either integration, clear the build argument at the repository root.

```sh
docker build --build-arg CIRCADIA_EXTRAS= -t circadia-minimal .
docker run --rm circadia-minimal check
```
