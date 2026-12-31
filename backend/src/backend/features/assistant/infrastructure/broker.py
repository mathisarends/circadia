import asyncio
import sys
from collections.abc import Coroutine
from typing import override

import aiomqtt

from backend.features.assistant.application import Climate
from backend.features.assistant.domain import (
    InvalidHeatingRequestError,
    Receipt,
    TemperatureReport,
    UnavailableError,
)
from circadia.adapters.encoding import encode
from circadia.adapters.heating_api import parse_heating_request
from circadia.adapters.mqtt import broker_client
from circadia.adapters.topics import MqttTopic
from circadia.config import MqttSettings

from .reports import HeatingState, RoomState, report

_TIMEOUT_SECONDS = 5


class BrokerClimate(Climate):
    @override
    async def read(
        self, room: str, *, sensor: str | None, heating: bool
    ) -> TemperatureReport:
        return await _run(_exchange(room, sensor=sensor, heating=heating))

    @override
    async def publish(
        self, room: str, *, temperature: float | None, duration: str | None
    ) -> Receipt:
        body = (
            {"action": "clear_override"}
            if temperature is None
            else {
                "action": "set_temperature",
                "temperature": temperature,
                "duration": duration,
            }
        )
        payload = encode(body).encode()
        try:
            parse_heating_request(payload)
        except ValueError as exc:
            raise InvalidHeatingRequestError from exc
        state = await _run(_exchange(room, sensor=None, heating=True, payload=payload))
        return Receipt(room=room, control=state.control is True)


async def _run[T](request: Coroutine[object, object, T]) -> T:
    try:
        if sys.platform == "win32" and not isinstance(
            asyncio.get_running_loop(), asyncio.SelectorEventLoop
        ):
            return await asyncio.to_thread(_with_selector, request)
        return await request
    except (aiomqtt.MqttError, OSError, ValueError) as exc:
        raise UnavailableError from exc


def _with_selector[T](request: Coroutine[object, object, T]) -> T:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        return runner.run(request)


async def _exchange(
    room: str, *, sensor: str | None, heating: bool, payload: bytes | None = None
) -> TemperatureReport:
    room_topic = f"{MqttTopic.ROOM_PREFIX}{room}{MqttTopic.STATE_SUFFIX}"
    heating_topic = f"{MqttTopic.ROOMS}{room}/heating/state"
    topics = [str(MqttTopic.STATUS)]
    if sensor is not None:
        topics.append(room_topic)
    if heating:
        topics.append(heating_topic)
    async with (
        asyncio.timeout(_TIMEOUT_SECONDS),
        broker_client(MqttSettings()) as client,
    ):
        messages = await _snapshots(client, topics)
        state = RoomState.model_validate_json(messages[room_topic]) if sensor else None
        plan = (
            HeatingState.model_validate_json(messages[heating_topic])
            if heating
            else None
        )
        if payload is not None:
            topic = f"{MqttTopic.ROOMS}{room}{MqttTopic.HEATING_INTENT}"
            await client.publish(topic, payload, qos=1, retain=False)
        return report(room, sensor, state, heating=plan)


async def _snapshots(client: aiomqtt.Client, topics: list[str]) -> dict[str, bytes]:
    subscriptions = [(topic, 1) for topic in topics]
    await client.subscribe(subscriptions)
    received: dict[str, bytes] = {}
    async for message in client.messages:
        topic = str(message.topic)
        if topic not in topics:
            continue
        if not isinstance(message.payload, (bytes, bytearray)) or not message.payload:
            raise UnavailableError
        if topic == MqttTopic.STATUS and message.payload != b"online":
            raise UnavailableError
        received[topic] = bytes(message.payload)
        if len(received) == len(topics):
            return received
    raise UnavailableError
