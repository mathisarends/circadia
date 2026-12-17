"""Follow the configured Zigbee sensors through z2mify and report to their rooms."""

import asyncio
import logging
from collections import deque
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from json import JSONDecodeError
from math import isfinite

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
_REPLAY_BUFFER_SIZE = 256
_DIAGNOSTICS = ContextVar[logging.Handler | None]("zigbee_diagnostics", default=None)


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
        self._sensors = _rooms_by_sensor(config)
        self._deliver = deliver
        self._journal = journal
        self._zigbee = zigbee
        self.resyncing = False
        self._pending: deque[StateReported] = deque(maxlen=_REPLAY_BUFFER_SIZE)
        self._activity_at: dict[str, datetime] = {}

    def rebind(self, config: Config) -> None:
        """Follow the sensors of another configuration from now on."""
        known = self._sensors
        self._rooms = tuple(config.rooms)
        self._sensors = _rooms_by_sensor(config)
        for device in self._zigbee.devices:
            if self._sensors.get(device.ieee) != known.get(device.ieee):
                self._activity_at.pop(device.ieee, None)
                self._check_capabilities(device)
        # During a resync z2mify announces the bridge and the sensors itself.
        if not self.resyncing:
            self._set_bridge(online=self._zigbee.bridge_online is True)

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
                self._pending.clear()
                self.resyncing = True
                self._set_bridge(online=False)
            case ConnectionRestored():
                self._journal.record("zigbee_reconnected", "")
            case Resynced():
                # Until the broker has replayed the retained messages, the bridge state and
                # availability may be those from before the outage.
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

        active = None if sensor.detects == "daylight" else read(lambda: _activity(report, sensor))
        if active is not None and not self._accept_activity(report, sensor):
            active = None
        lux = read(lambda: _number(report, Illuminance, sensor.lux_field))
        battery = read(lambda: _number(report, Battery, sensor.battery_field))
        if active is not None or lux is not None or battery is not None:
            age = 0.0
            if lux is not None:
                # An explicit field can select a property without a declared capability.
                at = (
                    report.value_updated_at(Illuminance)
                    if sensor.lux_field is None
                    else report.device_state.updated_at.get(sensor.lux_field)
                )
                if at is not None:
                    age = max(0.0, (report.at - at).total_seconds())
            # Availability is optional in Zigbee2MQTT. A live reading is evidence
            # for this device only, and never overrides an explicit offline state.
            if report.device.available is None and self._zigbee.bridge_online:
                self._set_availability(report.device, online=True)
            self._deliver(room, SensorReportEvent(report.device.ieee, active, lux, battery, age))

    def _accept_activity(self, report: StateReported, sensor: Sensor) -> bool:
        # A partial lux or battery update must never advance the activity timestamp.
        stamp = (
            report.value_updated_at(_activity_kind(sensor, report.device))
            if sensor.field is None
            else report.device_state.updated_at.get(sensor.field)
        )
        if stamp is None:
            return True
        address = report.device.ieee
        at = min(stamp, report.at)
        if at < self._activity_at.get(address, at):
            return False
        if self._zigbee.bridge_online and report.device.available is not False:
            self._activity_at[address] = at
        return True

    def _check_capabilities(self, device: Device) -> None:
        found = self._sensors.get(device.ieee)
        if found is None:
            return
        room, sensor = found
        if sensor.detects == "daylight":
            missing = sensor.lux_field is None and not device.has(Illuminance)
        else:
            missing = sensor.field is None and not device.has(_activity_kind(sensor, device))
        if missing:
            self._journal.record(
                "sensor_without_capability", room, sensor=device.ieee, detects=sensor.detects
            )

    def _set_bridge(self, *, online: bool) -> None:
        for room in self._rooms:
            self._deliver(room, ZigbeeBridgeAvailabilityEvent(online))
        if not online:
            return
        # A bridge-only reconnect need not republish availability (z2mify#25).
        # Restore the last published status, never cached movement or presence.
        for device in self._zigbee.devices:
            if device.available is True:
                self._set_availability(device, online=True)

    def _set_availability(self, device: Device, *, online: bool) -> None:
        found = self._sensors.get(device.ieee)
        if found is not None:
            self._deliver(found[0], SensorAvailabilityEvent(device.ieee, online))


def mqtt_transport(settings: MqttSettings, *, client_id: str = _CLIENT_ID) -> Transport:
    address = BrokerAddress(
        host=settings.host,
        port=settings.port,
        username=settings.username,
        password=settings.password.get_secret_value(),
    )
    return MqttTransport(address, client_id=client_id)


class ZigbeeLink:
    """Keep the configured sensors connected, across broker outages and new configurations."""

    def __init__(
        self, config: Config, deliver: Deliver, journal: Journal, *, client_id: str = _CLIENT_ID
    ) -> None:
        self._config = config
        self._deliver = deliver
        self._journal = journal
        # Names the broker echo that z2mify waits for, so each connection needs its own.
        self._client_id = client_id
        self._sensors: ZigbeeSensors | None = None

    def rebind(self, config: Config) -> None:
        self._config = config
        if self._sensors is not None:
            self._sensors.rebind(config)

    async def run(self, transport: Transport, tick: Callable[[], None]) -> None:
        """Report sensor events until cancelled.

        Retry the first connection with exponential backoff; z2mify handles later ones.
        """
        retry_seconds = _INITIAL_RETRY_SECONDS
        while True:
            z2m = Z2M(client_id=self._client_id, transport=transport)
            sensors = ZigbeeSensors(self._config, self._deliver, self._journal, z2m)
            self._sensors = sensors
            z2m.on(None, sensors.handle)
            try:
                with payload_diagnostics(self._journal):
                    async with z2m:
                        await _check_deadlines(z2m, sensors, tick, self._journal)
            except Z2MError as error:
                self._journal.record("zigbee_disconnected", "", error=str(error))
                # The bridge may have reported itself online before the attempt failed.
                sensors.handle(BridgeStateChanged(at=datetime.now(UTC), online=False))
            await asyncio.sleep(retry_seconds)
            retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)


@contextmanager
def payload_diagnostics(journal: Journal) -> Generator[None]:
    """Include messages rejected before z2mify emits a device event, also in replay."""
    logger = logging.getLogger("z2mify")
    handler = _RejectedPayloads(journal)
    token = _DIAGNOSTICS.set(handler)
    logger.addHandler(handler)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        _DIAGNOSTICS.reset(token)
        handler.close()


class _RejectedPayloads(logging.Handler):
    def __init__(self, journal: Journal) -> None:
        super().__init__(logging.WARNING)
        self._journal = journal

    def emit(self, record: logging.LogRecord) -> None:
        # z2mify#26 exposes skipped messages through logging. Limit the process-wide
        # handler to this decoder's task tree and keep raw device data out of JSON.
        if _DIAGNOSTICS.get() is not self:
            return
        match record.name, record.msg, record.args:
            case "z2mify.decoder", "Skipping malformed payload on %s: %s", (topic, error):
                reason = error.msg if isinstance(error, JSONDecodeError) else type(error).__name__
            case "z2mify.registry", "Skipping malformed device entry: %s", _:
                topic, reason = "zigbee2mqtt/bridge/devices", "Malformed device entry"
            case "z2mify.registry", "Skipping malformed group entry: %s", _:
                topic, reason = "zigbee2mqtt/bridge/groups", "Malformed group entry"
            case _:
                return
        self._journal.record("invalid_payload", "", topic=topic, error=reason)


async def _check_deadlines(
    z2m: Z2M, sensors: ZigbeeSensors, tick: Callable[[], None], journal: Journal
) -> None:
    while True:
        await asyncio.sleep(_TICK_INTERVAL_SECONDS)
        if sensors.resyncing:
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


def _rooms_by_sensor(config: Config) -> dict[str, tuple[str, Sensor]]:
    result = {}
    for room in config.rooms:
        for address, sensor in config.sensors_for(room).items():
            result[address] = (room, sensor)
    return result


def _activity(report: StateReported, sensor: Sensor) -> bool | None:
    kind = _activity_kind(sensor, report.device)
    key = sensor.field
    if key is None:
        if not report.contains(kind):
            return None
        key = report.device.get(kind).key
        active = report.reading(kind)
    elif key in report.payload:
        active = report.payload[key]
        # A configured key can select one of several exposed endpoints.
        for endpoint, capability in report.device.all(kind).items():
            if capability.key == key:
                active = report.reading(kind, endpoint)
                break
    else:
        return None
    if not isinstance(active, bool):
        raise ValueError(f"Invalid activity field {key}")
    return active


def _activity_kind(sensor: Sensor, device: Device) -> type[BinarySensor]:
    if sensor.detects == "motion":
        return Occupancy
    # Many radar presence sensors, such as the SONOFF SNZB-06P, only declare occupancy.
    if not device.has(Presence) and device.has(Occupancy):
        return Occupancy
    return Presence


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
