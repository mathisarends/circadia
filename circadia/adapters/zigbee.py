"""Follow the configured Zigbee sensors through z2mify and report to their rooms."""

import asyncio
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite
from time import monotonic

from z2mify import (
    Z2M,
    AnyEvent,
    AvailabilityChanged,
    Battery,
    BinarySensor,
    BridgeStateChanged,
    ConnectionFailed,
    ConnectionLost,
    ConnectionRestored,
    Decoder,
    Device,
    DeviceAdded,
    DeviceRemoved,
    Illuminance,
    Occupancy,
    Presence,
    Resynced,
    StateReported,
    SyncTimeout,
    Z2MError,
)
from z2mify.transport import BrokerAddress, MqttTransport, Transport

from circadia.application import Journal
from circadia.config import Config, MqttSettings, Sensor
from circadia.domain import (
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
)

type Deliver = Callable[[str, Event], None]

_CLIENT_ID = "circadia-zigbee"
_INITIAL_RETRY_SECONDS = 1
_MAX_RETRY_SECONDS = 30
_TICK_INTERVAL_SECONDS = 0.5
_REPLAY_TIMEOUT_SECONDS = 10
_REPLAY_BUFFER_SIZE = 256


class ZigbeeSensors:
    """Turn z2mify's events about the configured sensors into room events.

    `zigbee` is the `Z2M` client, or the `Decoder` of a replay, whose events go to `handle`.
    z2mify follows each device by IEEE address through renames, availability changes and
    reconnects. After a reconnect the sensors count again once z2mify has `Resynced`.
    """

    def __init__(
        self, config: Config, deliver: Deliver, journal: Journal, zigbee: Z2M | Decoder
    ) -> None:
        self._rooms = tuple(config.rooms)
        self._sensors: dict[str, tuple[str, Sensor]] = {}
        for name in config.rooms:
            for address, sensor in config.sensors_for(name).items():
                self._sensors[address] = (name, sensor)
        self._deliver = deliver
        self._journal = journal
        self._zigbee = zigbee
        self.resyncing = False
        self._replay_started: float | None = None
        self._pending: deque[StateReported] = deque(maxlen=_REPLAY_BUFFER_SIZE)

    def check_replay(self) -> None:
        # z2mify 0.5.0 has no timeout for a lost replay marker.
        if (
            self._replay_started is not None
            and monotonic() - self._replay_started >= _REPLAY_TIMEOUT_SECONDS
        ):
            raise ConnectionFailed("Timed out waiting for retained replay")

    def handle(self, event: AnyEvent) -> None:
        match event:
            case StateReported():
                self._report(event)
            case DeviceAdded(device=device):
                self._check_capabilities(device)
            case AvailabilityChanged(device=device, available=available):
                self._set_availability(device, online=available is True)
            case DeviceRemoved(device=device):
                self._set_availability(device, online=False)
            case BridgeStateChanged(online=online) if not self.resyncing:
                self._set_bridge(online=online)
            case ConnectionLost(reason=reason):
                self._journal.record("zigbee_disconnected", "", error=reason)
                # Without the broker no sensor can be trusted, as if the bridge were down.
                self._replay_started = None
                self._pending.clear()
                self.resyncing = True
                self._set_bridge(online=False)
            case ConnectionRestored():
                self._replay_started = monotonic()
                self._journal.record("zigbee_reconnected", "")
            case Resynced():
                # Until the broker has replayed the retained messages, the bridge state and
                # availability may be those from before the outage.
                self._replay_started = None
                self.resyncing = False
                if self._zigbee.bridge_online:
                    self._set_bridge(online=True)
                    for report in self._pending:
                        self._report(report)
                self._pending.clear()

    def _report(self, report: StateReported) -> None:
        found = self._sensors.get(report.device.ieee)
        # The broker replays a retained reading on every connect; it may be hours old.
        if found is None or report.retained:
            return
        # Live traffic can interleave with replay. Only release it once the
        # bridge and device availability for this connection are known.
        if self.resyncing:
            self._pending.append(report)
            return
        room, sensor = found

        def read[T](decode: Callable[[], T]) -> T | None:
            try:
                return decode()
            except ValueError as exc:
                self._journal.record(
                    "invalid_payload", room, sensor=report.device.ieee, error=str(exc)
                )
                return None

        active = None if sensor.role == "daylight" else read(lambda: _activity(report, sensor))
        lux = read(lambda: _number(report, Illuminance, sensor.lux_field))
        battery = read(lambda: _number(report, Battery, sensor.battery_field))
        if active is not None or lux is not None or battery is not None:
            age = 0.0
            if lux is not None:
                key = sensor.lux_field or report.device.get(Illuminance).key
                at = report.device_state.updated_at.get(key, report.at)
                age = max(0.0, (report.at - at).total_seconds())
            # Availability is optional in Zigbee2MQTT. A live reading is evidence
            # for this device only, and never overrides an explicit offline state.
            if report.device.available is None and self._zigbee.bridge_online:
                self._set_availability(report.device, online=True)
            self._deliver(room, SensorReportEvent(report.device.ieee, active, lux, battery, age))

    def _check_capabilities(self, device: Device) -> None:
        found = self._sensors.get(device.ieee)
        if found is None:
            return
        room, sensor = found
        if sensor.role == "daylight":
            missing = sensor.lux_field is None and not device.has(Illuminance)
        else:
            missing = sensor.field is None and not device.has(_activity_kind(sensor))
        if missing:
            self._journal.record(
                "sensor_without_capability", room, sensor=device.ieee, role=sensor.role
            )

    def _set_availability(self, device: Device, *, online: bool) -> None:
        found = self._sensors.get(device.ieee)
        if found is not None:
            self._deliver(found[0], SensorAvailabilityEvent(device.ieee, online))

    def _set_bridge(self, *, online: bool) -> None:
        for room in self._rooms:
            self._deliver(room, ZigbeeBridgeAvailabilityEvent(online))
        if not online:
            return
        # The rooms forgot their sensors while the bridge was away; z2mify only
        # reports availability when it changes.
        for device in self._zigbee.devices:
            if device.available is True:
                self._set_availability(device, online=True)


def mqtt_transport(settings: MqttSettings, *, client_id: str = _CLIENT_ID) -> Transport:
    address = BrokerAddress(
        host=settings.host,
        port=settings.port,
        username=settings.username,
        password=settings.password.get_secret_value(),
    )
    return MqttTransport(address, client_id=client_id)


async def follow_zigbee(
    config: Config,
    transport: Transport,
    deliver: Deliver,
    tick: Callable[[], None],
    journal: Journal,
) -> None:
    """Report sensor events until cancelled.

    Retry the first connection with exponential backoff; z2mify handles later ones.
    """
    retry_seconds = _INITIAL_RETRY_SECONDS
    while True:
        z2m = Z2M(client_id=_CLIENT_ID, transport=transport)
        sensors = ZigbeeSensors(config, deliver, journal, z2m)
        z2m.on(None, sensors.handle)
        try:
            async with z2m:
                await _check_deadlines(z2m, sensors, tick, journal)
        except Z2MError as error:
            journal.record("zigbee_disconnected", "", error=str(error))
            # The bridge may have reported itself online before the attempt failed.
            sensors.handle(BridgeStateChanged(at=datetime.now(UTC), online=False))
        await asyncio.sleep(retry_seconds)
        retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)


async def _check_deadlines(
    z2m: Z2M, sensors: ZigbeeSensors, tick: Callable[[], None], journal: Journal
) -> None:
    while True:
        await asyncio.sleep(_TICK_INTERVAL_SECONDS)
        if sensors.resyncing:
            sensors.check_replay()
            continue
        try:
            # The synchronous handler queues all reports preceding this session's echo.
            await z2m.sync()
        except ConnectionFailed:
            # z2mify reports the outage and reconnects in the background.
            continue
        except SyncTimeout as error:
            journal.record("zigbee_sync_timeout", "", error=str(error))
            continue
        if z2m.connected:
            tick()


def _activity_kind(sensor: Sensor) -> type[BinarySensor]:
    return Occupancy if sensor.role == "motion" else Presence


def _activity(report: StateReported, sensor: Sensor) -> bool | None:
    kind = _activity_kind(sensor)
    key = sensor.field
    if key is None:
        if not report.contains(kind):
            return None
        capability = report.device.get(kind)
        key = capability.key
        active = report.reading(kind)
    elif key in report.payload:
        active = report.payload[key]
        # A configured key can select one of several exposed endpoints.
        capability = None
        for endpoint, candidate in report.device.all(kind).items():
            if candidate.key == key:
                capability = candidate
                active = report.reading(kind, endpoint)
                break
    else:
        return None
    # Older z2mify versions compare JSON booleans and numbers as Python values.
    if isinstance(active, bool) and capability is not None:
        declared = capability.value_on if active else capability.value_off
        if isinstance(report.payload[key], bool) != isinstance(declared, bool):
            raise ValueError(f"Invalid activity field {key}")
    if not isinstance(active, bool):
        raise ValueError(f"Invalid activity field {key}")
    return active


def _number(
    report: StateReported, kind: type[Illuminance | Battery], field: str | None
) -> float | None:
    if field is None:
        if not report.contains(kind):
            return None
        key = report.device.get(kind).key
        value = report.reading(kind)
    elif field in report.payload:
        key = field
        value = report.payload[key]
    else:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or value < 0
        or not isfinite(value)
    ):
        raise ValueError(f"Invalid numeric field {key}")
    if kind is Battery:
        # Rounding by z2mify can hide an out-of-range percentage.
        raw = report.payload[key]
        if not isinstance(raw, (int, float)) or not 0 <= raw <= 100:
            raise ValueError(f"Invalid battery percentage {key}")
    return float(value)
