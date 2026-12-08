"""Follow the configured Zigbee sensors through z2mify and report to their rooms."""

import asyncio
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from math import isfinite

from pydantic import JsonValue
from z2mify import (
    Z2M,
    AnyEvent,
    AvailabilityChanged,
    BridgeStateChanged,
    ConnectionLost,
    ConnectionRestored,
    Decoder,
    Device,
    DeviceRemoved,
    StateReported,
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


class ZigbeeSensors:
    """Turn z2mify's events about the configured sensors into room events.

    `zigbee` is the `Z2M` client, or the `Decoder` of a replay, whose events go to `handle`.
    z2mify follows each device by IEEE address through renames, availability changes and
    reconnects.
    """

    def __init__(
        self, config: Config, deliver: Deliver, journal: Journal, zigbee: Z2M | Decoder
    ) -> None:
        self._rooms = tuple(config.rooms)
        self._sensors: dict[str, tuple[str, Sensor]] = {}
        for name, room in config.rooms.items():
            for address, sensor in room.sensors.items():
                self._sensors[address] = (name, sensor)
        self._deliver = deliver
        self._journal = journal
        self._zigbee = zigbee

    def handle(self, event: AnyEvent) -> None:
        match event:
            case StateReported():
                self._report(event)
            case AvailabilityChanged(device=device, available=available):
                self._set_availability(device, online=available is True)
            case DeviceRemoved(device=device):
                self._set_availability(device, online=False)
            case BridgeStateChanged(online=online):
                self._set_bridge(online=online)
            case ConnectionLost():
                self._journal.record("zigbee_disconnected", "")
                # Without the broker no sensor can be trusted, as if the bridge were down.
                self._set_bridge(online=False)
            case ConnectionRestored():
                self._journal.record("zigbee_reconnected", "")
                # z2mify reports only changes of the bridge state, so a retained state
                # that stayed the same gives no event after the reconnect.
                if self._zigbee.bridge_online:
                    self._set_bridge(online=True)

    def _report(self, report: StateReported) -> None:
        found = self._sensors.get(report.device.ieee)
        # The broker replays a retained reading on every connect; it may be hours old.
        if found is None or report.retained:
            return
        room, sensor = found
        if not any(key in report.payload for key in _keys(sensor)):
            return
        try:
            event = _sensor_report(report.device.ieee, sensor, report.payload)
        except ValueError as exc:
            self._journal.record("invalid_payload", room, sensor=report.device.ieee, error=str(exc))
            return
        self._deliver(room, event)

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


def mqtt_transport(settings: MqttSettings) -> Transport:
    address = BrokerAddress(
        host=settings.host,
        port=settings.port,
        username=settings.username,
        password=settings.password.get_secret_value(),
    )
    return MqttTransport(address, client_id=_CLIENT_ID)


async def follow_zigbee(
    config: Config, transport: Transport, deliver: Deliver, journal: Journal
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
                cancelled = asyncio.Event()
                await cancelled.wait()
        except Z2MError as error:
            journal.record("zigbee_disconnected", "", error=str(error))
            # The bridge may have reported itself online before the attempt failed.
            sensors.handle(BridgeStateChanged(at=datetime.now(UTC), online=False))
        await asyncio.sleep(retry_seconds)
        retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)


def _keys(sensor: Sensor) -> tuple[str, str, str]:
    return sensor.field, sensor.lux_field, sensor.battery_field


def _sensor_report(
    address: str, sensor: Sensor, payload: Mapping[str, JsonValue]
) -> SensorReportEvent:
    return SensorReportEvent(
        sensor=address,
        active=_activity(payload, sensor.field),
        lux=_number(payload, sensor.lux_field),
        battery=_number(payload, sensor.battery_field, max_value=100),
    )


def _activity(payload: Mapping[str, JsonValue], key: str) -> bool | None:
    if key not in payload:
        return None
    active = payload[key]
    if not isinstance(active, bool):
        raise ValueError(f"Expected boolean {key}")
    return active


def _number(
    payload: Mapping[str, JsonValue], key: str, *, max_value: float = float("inf")
) -> float | None:
    if key not in payload:
        return None
    value = payload[key]
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value <= max_value
        or not isfinite(value)
    ):
        raise ValueError(f"Invalid numeric field {key}")
    return float(value)
