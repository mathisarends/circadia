"""Circadia's own side of the MQTT broker: room requests in, room state out."""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress
from datetime import UTC
from uuid import uuid4

import aiomqtt

from circadia.adapters.encoding import encode
from circadia.adapters.room_api import RequestDecoder, state_payload
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock, Engine, Journal, RoomInbox, correlated
from circadia.config import Config, MqttSettings
from circadia.domain import State, zigbee_ready

_IDLE_CHECK_INTERVAL_SECONDS = 0.5
_INITIAL_RETRY_SECONDS = 1
_MAX_RETRY_SECONDS = 30
_STABLE_SESSION_SECONDS = 30
_ONLINE = "online"
_OFFLINE = "offline"


class MqttGateway:
    """Own Circadia's broker connection, in both directions.

    Room requests become events in the room inbox; the engine publishes room state back
    through `publish`. While disconnected, state is dropped: every new session starts by
    republishing all rooms. A failed publish ends the session for the same reason.

    Zigbee2MQTT traffic arrives through z2mify on a connection of its own, so an outage
    here leaves the sensors trusted and the lights automated.
    """

    def __init__(
        self, config: Config, clock: Clock, log: Journal, *, history: Journal | None = None
    ) -> None:
        self._history = history
        self._rooms = frozenset(config.rooms)
        self._requests = RequestDecoder(config)
        self._engine: Engine | None = None
        self._clock = clock
        self._log = log
        self._client: aiomqtt.Client | None = None
        self._publish_error: aiomqtt.MqttError | None = None

    async def rebind(self, config: Config) -> None:
        """Serve the rooms of another configuration from now on."""
        removed = self._rooms.difference(config.rooms)
        added = config.rooms.keys() - self._rooms
        self._rooms = frozenset(config.rooms)
        self._requests = RequestDecoder(config)
        if self._engine is not None:
            for room in added:
                await self.publish(room, self._engine.states[room])
        for room in removed:
            # An empty retained message deletes the last state from the broker.
            await self._retain_state(room, "")

    async def publish(self, room: str, state: State) -> None:
        client = self._client
        if client is None or self._engine is None or room not in self._rooms:
            return
        policy = self._engine.policy(room)
        payload = state_payload(
            state,
            policy=policy,
            zigbee_is_ready=zigbee_ready(policy, state),
            observed=self._clock.local().astimezone(UTC),
            elapsed=self._clock.elapsed(),
        )
        await self._retain_state(room, encode(payload))

    async def run(self, engine: Engine, inbox: RoomInbox, settings: MqttSettings) -> None:
        """Serve the engine until cancelled, reconnecting with exponential backoff."""
        self._engine = engine
        retry_seconds = _INITIAL_RETRY_SECONDS
        while True:
            started = self._clock.elapsed()
            try:
                await self._connect(engine, inbox, settings)
            except aiomqtt.MqttError as error:
                self._log.record("mqtt_disconnected", "", error=str(error))
            if self._clock.elapsed() - started > _STABLE_SESSION_SECONDS:
                retry_seconds = _INITIAL_RETRY_SECONDS
            await asyncio.sleep(retry_seconds)
            retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)

    async def _retain_state(self, room: str, payload: str) -> None:
        client = self._client
        if client is None:
            return
        topic = f"{MqttTopic.ROOM_PREFIX}{room}{MqttTopic.STATE_SUFFIX}"
        try:
            await _retain(client, topic, payload)
        except aiomqtt.MqttError as error:
            # The room is not at fault, so leave its worker running.
            if self._client is client:
                self._publish_error = error

    async def _connect(self, engine: Engine, inbox: RoomInbox, settings: MqttSettings) -> None:
        async with _engine_client(settings) as client:
            try:
                await self._session(client, engine, inbox)
            except (asyncio.CancelledError, aiomqtt.MqttError):
                # The broker sends the last will only after an unclean disconnect.
                with suppress(aiomqtt.MqttError):
                    await _retain(client, MqttTopic.STATUS, _OFFLINE)
                raise

    async def _session(self, client: aiomqtt.Client, engine: Engine, inbox: RoomInbox) -> None:
        self._publish_error = None
        self._client = client
        try:
            await client.subscribe(MqttTopic.ROOM_INTENT_FILTER, qos=1)
            for room, state in tuple(engine.states.items()):
                await self.publish(room, state)
                if self._publish_error is not None:
                    raise self._publish_error
            await _retain(client, MqttTopic.STATUS, _ONLINE)
            await self._consume(client, inbox)
        finally:
            self._client = None

    async def _consume(self, client: aiomqtt.Client, inbox: RoomInbox) -> None:
        messages = _messages_with_idle_checks(client, idle_seconds=_IDLE_CHECK_INTERVAL_SECONDS)
        async with aclosing(messages):
            async for message in messages:
                if self._publish_error is not None:
                    raise self._publish_error
                if message is not None:
                    self._dispatch(message, inbox)

    def _dispatch(self, message: aiomqtt.Message, inbox: RoomInbox) -> None:
        topic = str(message.topic)
        try:
            if not isinstance(message.payload, (bytes, bytearray)):
                raise ValueError("Expected a byte payload")
            events = self._requests.decode(
                topic, bytes(message.payload), message.retain, received_at=self._clock.elapsed()
            )
        except (ValueError, OverflowError, RecursionError) as exc:
            self._log.record("invalid_payload", "", topic=topic, error=str(exc))
            return
        if self._history is None:
            for room, event in events:
                inbox.put(room, event)
            return
        room = topic.removeprefix(MqttTopic.ROOM_PREFIX).removesuffix(MqttTopic.INTENT_SUFFIX)
        if room not in self._rooms:
            return
        try:
            payload = json.loads(message.payload)
        except (ValueError, RecursionError):
            payload = None
        identifier = payload.get("correlation_id") if events and isinstance(payload, dict) else None
        with correlated(identifier or uuid4().hex):
            self._history.record(
                "intent", room, topic=topic, payload=payload, retained=message.retain
            )
            for destination, event in events:
                inbox.put(destination, event)


def broker_client(
    settings: MqttSettings, *, identifier: str | None = None, will: aiomqtt.Will | None = None
) -> aiomqtt.Client:
    """Connect with the configured credentials. Without an identifier the broker picks one."""
    return aiomqtt.Client(
        settings.host,
        settings.port,
        username=settings.username,
        password=settings.password.get_secret_value(),
        identifier=identifier,
        will=will,
    )


def _engine_client(settings: MqttSettings) -> aiomqtt.Client:
    will = aiomqtt.Will(MqttTopic.STATUS, _OFFLINE, qos=1, retain=True)
    return broker_client(settings, identifier="circadia-engine", will=will)


async def _messages_with_idle_checks(
    client: aiomqtt.Client, *, idle_seconds: float
) -> AsyncGenerator[aiomqtt.Message | None]:
    """Deliver MQTT messages, and `None` every `idle_seconds` while none arrive.

    A failed publish of room state can then end the session without waiting for a request.
    """
    messages = client.messages
    # One read stays pending across idle timeouts: cancelling a read could drop a message
    # it had already taken off the queue.
    pending = asyncio.create_task(anext(messages))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=idle_seconds)
            if not done:
                yield None
                continue
            yield pending.result()
            pending = asyncio.create_task(anext(messages))
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


async def _retain(client: aiomqtt.Client, topic: str, payload: str) -> None:
    await client.publish(topic, payload, qos=1, retain=True)
