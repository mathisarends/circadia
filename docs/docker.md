# Run a release with Docker

Every [release](https://github.com/mathisarends/circadia/releases) comes with images for
`linux/amd64` and `linux/arm64`, which covers a Raspberry Pi with a 64-bit system. You need
Docker, but neither the repository nor Python.

| Image | Contains |
| --- | --- |
| `ghcr.io/mathisarends/circadia-engine` | The service that controls your lights |
| `ghcr.io/mathisarends/circadia-api` | The [live API](api.md) for phones and screens |
| `ghcr.io/mathisarends/circadia-dashboard` | The light simulator, with an example home |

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
of the broker's machine. The second file is `compose.yaml`:

```yaml
services:
  circadia:
    image: ghcr.io/mathisarends/circadia-engine:0.1.0
    command: ["run"]
    restart: unless-stopped
    read_only: true
    security_opt: [no-new-privileges:true]
    cap_drop: [ALL]
    env_file: .env
    volumes:
      - ./home:/app/config:ro
```

Let Circadia draft your rooms from Hue and Zigbee2MQTT, then review `home/circadia.yaml`.
The [configuration guide](configuration.md) explains every entry.

```sh
docker compose run --rm -T circadia init > home/circadia.yaml
docker compose run --rm circadia check
```

Start the service. From here on it controls real lights. To only log what it would do,
set `command: ["run", "--simulate-lights"]` first.

```sh
docker compose up -d
docker compose logs -f
```

## See which version runs

```sh
docker compose exec circadia circadia --version
```

## Update or go back

Read the [release notes](https://github.com/mathisarends/circadia/releases), change the
version in `compose.yaml` and check your file with the new version before you switch:

```sh
docker compose run --rm circadia check
docker compose up -d
```

If something is wrong, put the previous version back and run `docker compose up -d` again.

## With a checkout of the repository

The [Compose files](../compose.yaml) in the repository use the same images. Set
`CIRCADIA_VERSION` in `.env` to choose the release. To run your own changes instead, add
`--build`:

```sh
docker compose up -d --build
```
