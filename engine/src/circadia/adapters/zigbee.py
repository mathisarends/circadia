import asyncio
import logging
from collections import deque
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime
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
    Humidity,
    Illuminance,
    MessageSkipped,
    Occupancy,
    Presence,
    Resynced,
    StateReported,
    SyncTimeout,
    Temperature,
    Z2MError,
)
from z2mify.transport import BrokerAddress, MqttTransport, Transport

from circadia.adapters.activity import Activity
from circadia.adapters.radiators import Radiators
from circadia.application import Journal
from circadia.config import Config, MqttSettings, Sensor
from circadia.domain import (
    AirReportEvent,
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
_MAX_HELD_REPORTS = 256


class ZigbeeSensors:
    def __init__(
        self,
        config: Config,
        deliver: Deliver,
        journal: Journal,
        zigbee: Z2M | Decoder,
        *,
        activity: Activity | None = None,
    ) -> None:
        self._rooms = tuple(config.rooms)
        self._sensors = _rooms_by_sensor(config)
        self._deliver = deliver
        self._journal = journal
        self._zigbee = zigbee
        self._activity = activity
        self.resyncing = False
        self._held_reports: deque[StateReported] = deque(maxlen=_MAX_HELD_REPORTS)
        self._activity_at: dict[str, datetime] = {}

    def rebind(self, config: Config) -> None:
        known = self._sensors
        self._rooms = tuple(config.rooms)
        self._sensors = _rooms_by_sensor(config)
        for device in self._zigbee.devices:
            if self._sensors.get(device.ieee) != known.get(device.ieee):
                self._activity_at.pop(device.ieee, None)
                self._check_capabilities(device)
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
            case MessageSkipped(topic=topic, error=error):
                self._journal.record("invalid_payload", "", topic=topic, error=error)
            case ConnectionLost(reason=reason):
                self._journal.record("zigbee_disconnected", "", error=reason)
                self._held_reports.clear()
                self.resyncing = True
                self._set_bridge(online=False)
            case ConnectionRestored():
                self._journal.record("zigbee_reconnected", "")
            case Resynced():
                self._finish_resync()

    def _finish_resync(self) -> None:
        self.resyncing = False
        if self._zigbee.bridge_online:
            self._set_bridge(online=True)
            for report in self._held_reports:
                self._report(report)
        self._held_reports.clear()

    def _report(self, report: StateReported) -> None:
        found = self._sensors.get(report.device.ieee)
        stale = report.retained
        if found is None or stale:
            return
        if self.resyncing:
            self._held_reports.append(report)
            return
        room, sensor = found
        self._decode(room, sensor, report)

    def _decode(self, room: str, sensor: Sensor, report: StateReported) -> None:
        def read[T](decode: Callable[[], T]) -> T | None:
            try:
                return decode()
            except ValueError as exc:
                self._journal.record(
                    "invalid_payload", room, sensor=report.device.ieee, error=str(exc)
                )
                return None

        if sensor.detects == "climate":
            if report.device.available is not False and self._zigbee.bridge_online:
                temperature = read(lambda: _air_value(report, Temperature))
                humidity = read(lambda: _air_value(report, Humidity))
                battery = read(lambda: _number(report, Battery, sensor.battery_field))
                self._deliver(
                    room,
                    AirReportEvent(
                        report.device.ieee,
                        temperature=temperature,
                        humidity=humidity,
                        temperature_age=_age(report, Temperature),
                        humidity_age=_age(report, Humidity),
                        battery=battery,
                    ),
                )
            return
        active = (
            None
            if sensor.detects == "daylight"
            else read(lambda: _activity(report, sensor))
        )
        if active is not None and not self._accept_activity(
            report, sensor, active=active
        ):
            active = None
        if room not in self._rooms:
            return
        lux = read(lambda: _number(report, Illuminance, sensor.lux_field))
        battery = read(lambda: _number(report, Battery, sensor.battery_field))
        if active is not None or lux is not None or battery is not None:
            age = _lux_age(report, sensor) if lux is not None else 0.0
            availability_unknown = report.device.available is None
            if availability_unknown and self._zigbee.bridge_online:
                self._set_availability(report.device, online=True)
            self._deliver(
                room,
                SensorReportEvent(
                    report.device.ieee,
                    active=active,
                    lux=lux,
                    battery=battery,
                    lux_age_seconds=age,
                ),
            )

    def _accept_activity(
        self, report: StateReported, sensor: Sensor, *, active: bool
    ) -> bool:
        stamp = _value_updated_at(
            report, _activity_kind(sensor, report.device), sensor.field
        )
        address = report.device.ieee
        at = min(stamp, report.at) if stamp is not None else report.at
        if at < self._activity_at.get(address, at):
            return False
        if self._zigbee.bridge_online and report.device.available is not False:
            self._activity_at[address] = at
            if self._activity is not None:
                self._activity.report(address, at, active=active)
        return True

    def _check_capabilities(self, device: Device) -> None:
        found = self._sensors.get(device.ieee)
        if found is None:
            return
        room, sensor = found
        if sensor.detects == "climate":
            missing = not device.has(Temperature) or not device.has(Humidity)
        elif sensor.detects == "daylight":
            missing = sensor.lux_field is None and not device.has(Illuminance)
        else:
            missing = sensor.field is None and not device.has(
                _activity_kind(sensor, device)
            )
        if missing:
            self._journal.record(
                "sensor_without_capability",
                room,
                sensor=device.ieee,
                detects=sensor.detects,
            )

    def _set_bridge(self, *, online: bool) -> None:
        for room in self._rooms:
            self._deliver(room, ZigbeeBridgeAvailabilityEvent(online=online))
        if not online:
            if self._activity is not None:
                self._activity.disconnect()
            return
        for device in self._zigbee.devices:
            if device.available is True:
                self._set_availability(device, online=True)

    def _set_availability(self, device: Device, *, online: bool) -> None:
        found = self._sensors.get(device.ieee)
        if not online and self._activity is not None:
            self._activity.offline(device.ieee)
        if found is not None and found[0] in self._rooms:
            self._deliver(found[0], SensorAvailabilityEvent(device.ieee, online=online))


def mqtt_transport(settings: MqttSettings, *, client_id: str = _CLIENT_ID) -> Transport:
    address = BrokerAddress(
        host=settings.host,
        port=settings.port,
        username=settings.username,
        password=settings.password.get_secret_value(),
    )
    return MqttTransport(address, client_id=client_id)


class ZigbeeLink:
    def __init__(
        self,
        config: Config,
        deliver: Deliver,
        journal: Journal,
        *,
        client_id: str = _CLIENT_ID,
        radiators: Radiators | None = None,
    ) -> None:
        self._config = config
        self._radiators = radiators
        self.activity: Activity | None = None
        self._deliver = deliver
        self._journal = journal
        self._client_id = client_id
        self._sensors: ZigbeeSensors | None = None

    def rebind(self, config: Config) -> None:
        self._config = config
        if self._radiators is not None:
            self._radiators.rebind(config)
        if self._sensors is not None:
            self._sensors.rebind(config)

    async def run(self, transport: Transport, tick: Callable[[], None]) -> None:
        retry_seconds = _INITIAL_RETRY_SECONDS
        while True:
            z2m = Z2M(client_id=self._client_id, transport=transport)
            sensors = ZigbeeSensors(
                self._config, self._deliver, self._journal, z2m, activity=self.activity
            )
            self._sensors = sensors
            z2m.on(None, sensors.handle)
            if self._radiators is not None:
                self._radiators.attach(z2m)
            try:
                with muted_z2mify_logs():
                    async with z2m:
                        await _check_deadlines(
                            z2m, sensors, tick, journal=self._journal
                        )
            except Z2MError as error:
                self._journal.record("zigbee_disconnected", "", error=str(error))
                sensors.handle(BridgeStateChanged(at=datetime.now(UTC), online=False))
            finally:
                if self._radiators is not None:
                    self._radiators.disconnect()
            await asyncio.sleep(retry_seconds)
            retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)


@contextmanager
def muted_z2mify_logs() -> Generator[None]:
    logger = logging.getLogger("z2mify")
    handler = logging.NullHandler()
    logger.addHandler(handler)
    try:
        yield
    finally:
        logger.removeHandler(handler)


async def _check_deadlines(
    z2m: Z2M, sensors: ZigbeeSensors, tick: Callable[[], None], *, journal: Journal
) -> None:
    while True:
        await asyncio.sleep(_TICK_INTERVAL_SECONDS)
        if sensors.resyncing:
            continue
        try:
            await z2m.sync()
        except ConnectionFailed:
            continue
        except SyncTimeout as error:
            journal.record("zigbee_sync_timeout", "", error=str(error))
            continue
        if z2m.connected:
            tick()


def _rooms_by_sensor(config: Config) -> dict[str, tuple[str, Sensor]]:
    result = {}
    for room, settings in config.home.rooms.items():
        for sensor in settings.sensors.values():
            if room in config.rooms or sensor.activity:
                result[sensor.zigbee] = (room, sensor)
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
    if not device.has(Presence) and device.has(Occupancy):
        return Occupancy
    return Presence


def _lux_age(report: StateReported, sensor: Sensor) -> float:
    at = _value_updated_at(report, Illuminance, sensor.lux_field)
    return max(0.0, (report.at - at).total_seconds()) if at else 0.0


def _age(report: StateReported, kind: type[Temperature | Humidity]) -> float:
    if not report.contains(kind):
        return 0
    at = report.value_updated_at(kind)
    return max(0, (report.at - at).total_seconds()) if at else 0


def _air_value(
    report: StateReported, kind: type[Temperature | Humidity]
) -> float | None:
    if not report.contains(kind):
        return None
    value = report.reading(kind)
    low, high = (0, 100) if kind is Humidity else (-50, 80)
    if value is None or not low <= value <= high:
        raise ValueError(f"Invalid {kind.__name__} reading")
    return float(value)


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
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if not is_number or value < 0 or not isfinite(value):
        raise ValueError(f"Invalid numeric field {key}")
    if kind is Battery:
        unrounded = report.payload[key]
        if not isinstance(unrounded, (int, float)) or not 0 <= unrounded <= 100:
            raise ValueError(f"Invalid battery percentage {key}")
    return float(value)


def _value_updated_at(
    report: StateReported, kind: type[BinarySensor | Illuminance], field: str | None
) -> datetime | None:
    if field is None:
        return report.value_updated_at(kind)
    return report.device_state.updated_at.get(field)
