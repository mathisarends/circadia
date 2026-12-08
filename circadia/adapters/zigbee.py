"""Follow the configured Zigbee sensors through z2mify and report to their rooms."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from enum import StrEnum
from math import isfinite
from types import TracebackType
from typing import Self, TypedDict

from pydantic import JsonValue, TypeAdapter
from z2mify import (
    Z2M,
    AnyEvent,
    AvailabilityChanged,
    Capability,
    ConnectionLost,
    ConnectionRestored,
    Device,
    DeviceAdded,
    DeviceRemoved,
    ValueChanged,
    Z2MError,
)
from z2mify.transport import BrokerAddress, Message, MqttTransport, Session, Transport

from circadia.adapters.topics import MqttTopic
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
    """Turn z2mify's view of the configured sensors into room events.

    z2mify follows each device by IEEE address through renames, availability changes and
    reconnects. It does not report Zigbee2MQTT's bridge state or whether a message was
    retained, so a wrapper around its transport reads the bridge state and drops retained
    readings, which may be old.

    Entering connects and waits for the device inventory. After that z2mify reconnects
    on its own, until the context exits.
    """

    def __init__(
        self,
        config: Config,
        deliver: Deliver,
        journal: Journal,
        *,
        transport: Transport,
        reconnect_backoff_seconds: tuple[float, float] = (
            _INITIAL_RETRY_SECONDS,
            _MAX_RETRY_SECONDS,
        ),
    ) -> None:
        self._rooms = tuple(config.rooms)
        self._sensors: dict[str, tuple[str, Sensor]] = {}
        for name, room in config.rooms.items():
            for address, sensor in room.sensors.items():
                self._sensors[address] = (name, sensor)
        self._deliver = deliver
        self._journal = journal
        self._z2m = Z2M(
            client_id=_CLIENT_ID,
            reconnect_backoff=reconnect_backoff_seconds,
            transport=_BridgeTap(transport, self._bridge_state),
        )
        # Every report counts: a motion sensor repeats `true` for each movement.
        self._z2m.on(None, self._handle, include_unchanged=True)

    async def __aenter__(self) -> Self:
        try:
            await self._z2m.connect()
        except BaseException:
            # The bridge may have reported itself online before the attempt failed.
            self._broadcast(ZigbeeBridgeAvailabilityEvent(online=False))
            raise
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._z2m.close()

    def _handle(self, event: AnyEvent) -> None:
        match event:
            case ValueChanged(device=device, capability=capability):
                self._report(device, capability)
            case AvailabilityChanged(device=device, available=available):
                self._set_availability(device, online=available is True)
            case DeviceAdded(device=device):
                self._check_field(device)
            case DeviceRemoved(device=device):
                self._set_availability(device, online=False)
            case ConnectionLost():
                self._journal.record("zigbee_disconnected", "")
                # Without the broker no sensor can be trusted, as if the bridge were down.
                self._broadcast(ZigbeeBridgeAvailabilityEvent(online=False))
            case ConnectionRestored():
                self._journal.record("zigbee_reconnected", "")

    def _report(self, device: Device, capability: Capability) -> None:
        """Report the configured values of one message once.

        z2mify emits one event per value, with every value of the message already in
        the device state. The first configured key the message contains reports them
        together, so the light level is known before a movement is handled.
        """
        found = self._sensors.get(device.ieee)
        if found is None:
            return
        room, sensor = found
        key = next((name for name in capability.keys if name in _keys(sensor)), None)
        if key is None:
            return
        state = device.state
        stamp = state.updated_at[key]
        reported = [field for field in _keys(sensor) if state.updated_at.get(field) == stamp]
        if reported[0] != key:
            return
        try:
            report = _sensor_report(
                device.ieee, sensor, {field: state.raw[field] for field in reported}
            )
        except ValueError as exc:
            self._journal.record("invalid_payload", room, sensor=device.ieee, error=str(exc))
            return
        self._deliver(room, report)

    def _set_availability(self, device: Device, *, online: bool) -> None:
        found = self._sensors.get(device.ieee)
        if found is not None:
            self._deliver(found[0], SensorAvailabilityEvent(device.ieee, online))

    def _check_field(self, device: Device) -> None:
        """Without an expose for its field, z2mify never reports the sensor's activity."""
        found = self._sensors.get(device.ieee)
        if found is None:
            return
        room, sensor = found
        features = (*device.capabilities, *device.raw_features)
        if not any(sensor.field in feature.keys for feature in features):
            self._journal.record(
                "sensor_field_missing", room, sensor=device.ieee, field=sensor.field
            )

    def _bridge_state(self, payload: bytes) -> None:
        try:
            online = _is_online(payload)
        except ValueError as exc:
            self._journal.record(
                "invalid_payload", "", topic=MqttTopic.BRIDGE_STATE, error=str(exc)
            )
            return
        self._broadcast(ZigbeeBridgeAvailabilityEvent(online))
        if not online:
            return
        # The rooms forgot their sensors while the bridge was away; z2mify only
        # reports availability when it changes.
        for device in self._z2m.devices:
            if device.available is True:
                self._set_availability(device, online=True)

    def _broadcast(self, event: Event) -> None:
        for room in self._rooms:
            self._deliver(room, event)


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
        try:
            async with ZigbeeSensors(config, deliver, journal, transport=transport):
                cancelled = asyncio.Event()
                await cancelled.wait()
        except Z2MError as error:
            journal.record("zigbee_disconnected", "", error=str(error))
        await asyncio.sleep(retry_seconds)
        retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)


class _AvailabilityState(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"


class _AvailabilityPayload(TypedDict):
    state: _AvailabilityState


_AVAILABILITY_ADAPTER = TypeAdapter(_AvailabilityPayload)


class _BridgeTap(Transport):
    """Read what z2mify leaves out before it sees the message."""

    def __init__(self, inner: Transport, bridge_state: Callable[[bytes], None]) -> None:
        self._inner = inner
        self._bridge_state = bridge_state

    @asynccontextmanager
    async def connect(self) -> AsyncGenerator[Session]:
        async with self._inner.connect() as session:
            yield _TappedSession(session, self._bridge_state)


class _TappedSession(Session):
    def __init__(self, inner: Session, bridge_state: Callable[[bytes], None]) -> None:
        self._inner = inner
        self._bridge_state = bridge_state

    async def subscribe(self, topic_filter: str) -> None:
        await self._inner.subscribe(topic_filter)

    async def publish(self, topic: str, payload: bytes, *, retain: bool = False) -> None:
        await self._inner.publish(topic, payload, retain=retain)

    async def messages(self) -> AsyncIterator[Message]:
        async for message in self._inner.messages():
            if message.topic == MqttTopic.BRIDGE_STATE and message.payload:
                self._bridge_state(message.payload)
            elif message.retain and not _is_current_when_retained(message.topic):
                continue
            yield message


def _is_current_when_retained(topic: str) -> bool:
    """Zigbee2MQTT keeps its inventory and availability current; a retained reading is old."""
    return topic.startswith(MqttTopic.BRIDGE_PREFIX) or topic.endswith(
        MqttTopic.AVAILABILITY_SUFFIX
    )


def _keys(sensor: Sensor) -> tuple[str, str, str]:
    """The keys a sensor reports, the one that marks activity first."""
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


def _is_online(data: bytes) -> bool:
    payload = _AVAILABILITY_ADAPTER.validate_json(data)
    return payload["state"] is _AvailabilityState.ONLINE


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
