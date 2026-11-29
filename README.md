# Circadia · Ambient Light Engine

Circadia steuert die Beleuchtung in Flur, Arbeitszimmer und Küche anhand von Bewegung, Präsenz, Tageslicht und Uhrzeit. Der Python-Dienst läuft lokal und kann dieselben Nachrichten im Replay, an einem MQTT-Broker mit simulierten Leuchten oder mit einer Hue Bridge verarbeiten.

## In zwei Minuten ohne Hardware ausprobieren

Im Projektverzeichnis mit installiertem uv ausführen. uv richtet Python 3.13 und die im Lockfile festgelegten Abhängigkeiten ein.

```sh
uv sync --locked
uv run circadia check
uv run circadia replay examples/hallway.jsonl
uv run pytest
```

Der Flur-Replay schaltet bei Sekunde 1 die Szene `day` ein. Eine zweite Bewegung bei Sekunde 12 verlängert die Nachlaufzeit. Bei Sekunde 42 geht das Licht aus. Die virtuelle Uhr überspringt die Wartezeit. Jede JSONL-Zeile enthält `at` in Sekunden sowie optional `topic`, `payload` und `retained`. Eine Zeile nur mit `at` lässt Zeit verstreichen. Mit `--start 2026-11-29T18:29:45+01:00` lässt sich auch der Szenenwechsel während der Belegung beobachten.

Die Dienstkonfiguration steht in [config/circadia.yaml](config/circadia.yaml). Für eigene Experimente eine Kopie anlegen und über `uv run circadia --config pfad/zur/datei.yaml replay examples/hallway.jsonl` laden. Die Adressen, Hue-UUIDs und Payloads im Beispiel sind synthetisch. Der zusätzliche Einstiegspunkt `ambient-light-engine --simulate` gehört zum separaten Offline-Prototyp und verwendet [config/example.yaml](config/example.yaml).

## Konfiguration und Verhalten

- Pro Sensor eine kleingeschriebene, in Anführungszeichen gesetzte IEEE-Adresse, die Rolle `motion` oder `presence` und das boolesche Gerätefeld angeben. `lux_field` und `battery_field` sind anpassbar. Die Geräteliste von Zigbee2MQTT ordnet auch umbenannte Geräte ihrem Raum zu.
- Pro Raum eine Hue-Light-UUID und optional eigene Werte für `timeout`, `override_timeout` (Sekunden) und `daylight` (Lux) eintragen. Szenen enthalten Helligkeit in Prozent und Farbtemperatur in Kelvin. Der gemeinsame Tagesplan verwendet die konfigurierte lokale Zeitzone. Vor dem ersten Eintrag gilt die letzte Szene des Vortags.
- Bewegung schaltet direkt. Jede aktive Präsenzmeldung hält das Licht. Für die Freigabe zum Ausschalten braucht der Dienst frische Meldungen aller Präsenzsensoren. In einem reinen PIR-Raum zählt die Zeit seit der letzten Bewegung. Der letzte bekannte Luxwert sperrt das Einschalten ab dem Schwellwert. Ohne Luxwert darf Bewegung einschalten.
- Eine manuelle Änderung pausiert die Automatik bis zum früheren von zwei Zeitpunkten, dem Ablauf des Override-Timeouts oder dem Ende der Nachlaufzeit bei bestätigter Leere. Die Sensorbeobachtung läuft währenddessen weiter.
- Ein Offline-Ereignis verwirft die Belegung und den Ausschalttermin des betroffenen Raums. Nach einer MQTT-Unterbrechung geschieht das für alle Räume. Zur Wiederaufnahme müssen Bridge und zugehörige Geräte online sein. Retained-Telemetrie und beim Abonnieren zugestellte alte Intents lösen keine Aktion aus. Wie schnell ein physischer Ausfall erkannt wird, hängt vom Availability-Verhalten des Geräts und von Zigbee2MQTT ab.
- Hue-Updates werden mit den erwarteten Teilwerten eines eigenen Schreibvorgangs für bis zu drei Sekunden abgeglichen. Eine abweichende Helligkeit, Farbe, Farbtemperatur oder ein anderer Schaltzustand löst ein Override aus. Zeitfenster und Toleranzen müssen mit den späteren Leuchten geprüft werden.

## MQTT für Entwicklung und Jarvis

`uv run --env-file .env circadia run --simulate-lights` verbindet den Dienst mit einem vorhandenen Broker und protokolliert die Lichtbefehle. Er verwendet `MQTT_HOST` (Standard `localhost`), `MQTT_PORT` (1883), `MQTT_USERNAME` und `MQTT_PASSWORD`. Für Hue-Betrieb `circadia run` zusammen mit `HUE_BRIDGE_IP` und `HUE_APP_KEY` verwenden.

| Topic | Semantik |
| --- | --- |
| `zigbee2mqtt/bridge/devices` | Inventar mit `ieee_address` und `friendly_name` |
| `zigbee2mqtt/bridge/state`, `zigbee2mqtt/<name>/availability` | `{"state":"online"}` oder `{"state":"offline"}` |
| `zigbee2mqtt/<name>` | Aktuelle Gerätetelemetrie, z. B. `{"occupancy":true,"illuminance":24}` |
| `circadia/rooms/<raum>/state` | Retained JSON mit `observed_at`, `ready`, `bridge`, `online`, `occupied`, `light_on`, `scene`, `lux`, `battery`, `off_at` und `override_until`. Zeitpunkte sind UTC, unbekannte Werte sind `null`. |
| `circadia/status` | Retained `online` nach MQTT-Anmeldung und Abonnements, `offline` als Last Will. Vor dem Auswerten gespeicherter Raumzustände prüfen. |
| `circadia/rooms/<raum>/intent` | JSON ohne Retain. Unterstützt `{"action":"scene","scene":"evening"}`, `{"action":"set_override"}` und `{"action":"clear_override"}`. |

Ein expliziter Szenenwunsch kann auch bei Tageslicht schalten. Der Dienst akzeptiert nur konfigurierte Szenen und schaltet bei unbekannter Verfügbarkeit nicht. Diagnose und Eventlog stehen als JSON-Zeilen auf stdout zur Verfügung. Compose rotiert das Engine-Log. Für die Analyse z. B. `docker compose logs --no-log-prefix ambient-engine > local/events.jsonl` verwenden.

## Compose auf jarvis

Die Basiskonfiguration startet Mosquitto mit Authentifizierung und den Dienst mit simulierten Leuchten. Der Hardware-Zusatz aktiviert Zigbee2MQTT und Hue. Die Befehle unten sind für Linux auf dem Pi.

1. `mkdir -p local/zigbee2mqtt`, `cp .env.example .env` und `chmod 600 .env` ausführen. Die lokale Raumkonfiguration nach `local/rooms.yaml` kopieren und `CIRCADIA_CONFIG=./local/rooms.yaml` setzen, wenn eigene Geräte verwendet werden.
2. Die Passwortdatei einmalig anlegen. Der erste Aufruf mit `-c` ist nur für eine neue Datei gedacht. Für spätere Kennwortänderungen `-c` weglassen. Die ACL verwendet die Namen `circadia`, `zigbee2mqtt` und optional `jarvis`.

   ```sh
   docker run --rm -it -v "$PWD/local:/secret" --entrypoint mosquitto_passwd eclipse-mosquitto:2 -c /secret/mosquitto.passwd circadia
   docker run --rm -it -v "$PWD/local:/secret" --entrypoint mosquitto_passwd eclipse-mosquitto:2 /secret/mosquitto.passwd zigbee2mqtt
   docker run --rm -it -v "$PWD/local:/secret" --entrypoint mosquitto_passwd eclipse-mosquitto:2 /secret/mosquitto.passwd jarvis
   sudo chown 1883:1883 local/mosquitto.passwd
   sudo chmod 600 local/mosquitto.passwd
   ```

3. Das erste Passwort als `MQTT_PASSWORD` und das zweite als `ZIGBEE_MQTT_PASSWORD` in `.env` setzen. `docker compose up -d --build` startet den Stack im Simulationsbetrieb. Der veröffentlichte Broker-Port bindet standardmäßig an Loopback. Für externe Clients `MQTT_BIND` auf die gewünschte LAN- oder Tailscale-Adresse setzen. Für beide Schnittstellen zwei explizite Portbindungen konfigurieren.
4. Mit angeschlossenem USB-Koordinator die Vorlage `deploy/zigbee2mqtt.yaml` bei der **Ersteinrichtung** nach `local/zigbee2mqtt/configuration.yaml` kopieren. `ZIGBEE_DEVICE` auf den stabilen Pfad unter `/dev/serial/by-id/` und `ZIGBEE_ADAPTER` auf den Treibertyp des Modells setzen. Die Bridge-IP und den Hue-App-Key ergänzen. Danach `docker compose -f compose.yaml -f compose.hardware.yaml up -d --build` ausführen.
5. Pairing zeitlich begrenzt über `zigbee2mqtt/bridge/request/permit_join` öffnen. Inventar, Availability und Telemetrie beim Betreten, Stillsitzen und Verlassen je Modell aufzeichnen und als bereinigte Regressionstest-Fixtures übernehmen. Die Occupancy-/Presence-Feldnamen und Lux-Einheiten in der Raumkonfiguration prüfen. Das gesamte Verzeichnis `local/zigbee2mqtt` nach dem Pairing geschützt sichern. Es enthält den generierten Netzwerkschlüssel und die Gerätedatenbank.

Für den Hue-Smoke-Test zuerst einen Raum konfigurieren. Licht durch Bewegung einschalten, sitzen bleiben, über die Hue-App dimmen und den Override im Raum-Topic beobachten. Anschließend bei laufender Nachlaufzeit den Sensor offline nehmen und prüfen, dass das Licht an bleibt. Erst nach frischen Sensordaten wieder freigeben. Die 300-ms-Vorgabe am echten Aufbau von der erkannten Bewegung bis zur Lichtreaktion messen.

## Architektur und Checks

Die synchrone Funktion `circadia.domain.decide` berechnet aus Zustand, Ereignis, monotoner Zeit und lokaler Uhrzeit den nächsten Zustand und einen optionalen Lichtbefehl. Timer sind `Tick`-Ereignisse. Die Anwendung serialisiert die Verarbeitung pro Raum und bestätigt einen Lichtzustand erst nach erfolgreichem Schreiben. Die Ports für Licht, Uhr, Zustandsausgabe und Journal werden per Dishka verdrahtet. Zigbee2MQTT, aiomqtt und hueify sitzen in den Adaptern.

```sh
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run pylint src
uv run pytest --cov=circadia --cov-report=term-missing
uv build
```

Der Integrationstest startet einen temporären Broker auf Loopback. Er verwendet lokal Mosquitto, sofern verfügbar, andernfalls aMQTT aus der Dev-Gruppe. GitHub Actions installiert Mosquitto, prüft das Lockfile, führt die Qualitätschecks aus und baut und startet das Container-Image zur Konfigurationsprüfung. Pairing, physische Hue-Rückmeldungen und die Ende-zu-Ende-Latenz bleiben Hardware-Abnahmetests.
