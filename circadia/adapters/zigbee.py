"""Follow the configured Zigbee sensors through z2mify and report to their rooms."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite

from pydantic import JsonValue
from z2mify import (
    Z2M,
    AnyEvent,
    AvailabilityChanged,
    Battery,
    BinarySensor,
    BridgeStateChanged,
    ConnectionLost,
    ConnectionRestored,
    Decoder,
    Device,
    DeviceAdded,
    DeviceRemoved,
    Illuminance,
    NumericSensor,
    Occupancy,
    Presence,
    Resynced,
    StateReported,
    Z2MError,
)
from z2mify.transport import BrokerAddress, Message, MqttTransport, Session, Transport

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
# A message aiomqtt has received reaches z2mify within a few loop iterations, far below this.
_QUIET_SECONDS = 0.05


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
        for name, room in config.rooms.items():
            for address, sensor in room.sensors.items():
                self._sensors[address] = (name, sensor)
        self._deliver = deliver
        self._journal = journal
        self._zigbee = zigbee
        self._resyncing = False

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
            case BridgeStateChanged(online=online) if not self._resyncing:
                self._set_bridge(online=online)
            case ConnectionLost(reason=reason):
                self._journal.record("zigbee_disconnected", "", error=reason)
                # Without the broker no sensor can be trusted, as if the bridge were down.
                self._resyncing = True
                self._set_bridge(online=False)
            case ConnectionRestored():
                self._journal.record("zigbee_reconnected", "")
            case Resynced():
                # Until the broker has replayed the retained messages, the bridge state and
                # availability may be those from before the outage.
                self._resyncing = False
                if self._zigbee.bridge_online:
                    self._set_bridge(online=True)

    def _report(self, report: StateReported) -> None:
        found = self._sensors.get(report.device.ieee)
        # The broker replays a retained reading on every connect; it may be hours old.
        if found is None or report.retained:
            return
        room, sensor = found
        keys = _Keys.of(sensor, report.device)
        if not any(key in report.payload for key in keys.present()):
            return
        try:
            event = _sensor_report(report.device.ieee, keys, report.payload)
        except ValueError as exc:
            self._journal.record("invalid_payload", room, sensor=report.device.ieee, error=str(exc))
            return
        self._deliver(room, event)

    def _check_capabilities(self, device: Device) -> None:
        found = self._sensors.get(device.ieee)
        if found is None:
            return
        room, sensor = found
        if _Keys.of(sensor, device).activity is None:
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


class TickingTransport(Transport):
    """Let rooms check their deadlines from within the Zigbee message stream.

    Every `interval_seconds`, once the connection has been quiet for `quiet_seconds`, call
    `tick` between two messages. Reports that arrived before a deadline check therefore reach
    their rooms before it. While disconnected, no sensor is trusted and nothing is checked.
    """

    def __init__(
        self,
        transport: Transport,
        tick: Callable[[], None],
        *,
        interval_seconds: float = _TICK_INTERVAL_SECONDS,
        quiet_seconds: float = _QUIET_SECONDS,
    ) -> None:
        self._transport = transport
        self._ticks = _Ticks(tick, interval_seconds, quiet_seconds)

    def connect(self) -> AbstractAsyncContextManager[Session]:
        return _ticking_session(self._transport, self._ticks)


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


class _Ticks:
    def __init__(
        self, tick: Callable[[], None], interval_seconds: float, quiet_seconds: float
    ) -> None:
        self._tick = tick
        self._interval_seconds = interval_seconds
        self._quiet_seconds = quiet_seconds
        self._due = 0.0

    def wait_seconds(self, now: float) -> float:
        return max(self._due - now, self._quiet_seconds)

    def tick(self, now: float) -> None:
        self._tick()
        self._due = now + self._interval_seconds


class _TickingSession(Session):
    def __init__(self, session: Session, ticks: _Ticks) -> None:
        self._session = session
        self._ticks = ticks

    async def subscribe(self, topic_filter: str) -> None:
        await self._session.subscribe(topic_filter)

    async def publish(self, topic: str, payload: bytes, *, retain: bool = False) -> None:
        await self._session.publish(topic, payload, retain=retain)

    def messages(self) -> AsyncIterator[Message]:
        return _messages_with_ticks(self._session.messages(), self._ticks)


@asynccontextmanager
async def _ticking_session(transport: Transport, ticks: _Ticks) -> AsyncGenerator[Session]:
    async with transport.connect() as session:
        yield _TickingSession(session, ticks)


async def _messages_with_ticks(
    messages: AsyncIterator[Message], ticks: _Ticks
) -> AsyncGenerator[Message]:
    loop = asyncio.get_running_loop()
    # One read stays pending across ticks: cancelling a read could drop a message it had
    # already taken off the queue.
    pending = asyncio.create_task(_next(messages))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=ticks.wait_seconds(loop.time()))
            if not done:
                ticks.tick(loop.time())
                continue
            message = pending.result()
            if message is None:
                return
            yield message
            pending = asyncio.create_task(_next(messages))
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


async def _next(messages: AsyncIterator[Message]) -> Message | None:
    return await anext(messages, None)


@dataclass(frozen=True)
class _Keys:
    """The payload keys of a sensor's readings; `None` where the device has no such reading."""

    activity: str | None
    lux: str | None
    battery: str | None

    @classmethod
    def of(cls, sensor: Sensor, device: Device) -> "_Keys":
        activity: type[BinarySensor] = Occupancy if sensor.role == "motion" else Presence
        return cls(
            activity=_key(sensor.field, device, activity),
            lux=_key(sensor.lux_field, device, Illuminance),
            battery=_key(sensor.battery_field, device, Battery),
        )

    def present(self) -> tuple[str, ...]:
        return tuple(key for key in (self.activity, self.lux, self.battery) if key is not None)


def _key(
    configured: str | None, device: Device, kind: type[BinarySensor | NumericSensor]
) -> str | None:
    if configured is not None:
        return configured
    if not device.has(kind):
        return None
    return device.get(kind).key


def _sensor_report(
    address: str, keys: _Keys, payload: Mapping[str, JsonValue]
) -> SensorReportEvent:
    return SensorReportEvent(
        sensor=address,
        active=_activity(payload, keys.activity),
        lux=_number(payload, keys.lux),
        battery=_number(payload, keys.battery, max_value=100),
    )


def _activity(payload: Mapping[str, JsonValue], key: str | None) -> bool | None:
    if key is None or key not in payload:
        return None
    active = payload[key]
    if not isinstance(active, bool):
        raise ValueError(f"Expected boolean {key}")
    return active


def _number(
    payload: Mapping[str, JsonValue], key: str | None, *, max_value: float = float("inf")
) -> float | None:
    if key is None or key not in payload:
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
