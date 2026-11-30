"""Connect the engine to the MQTT broker: consume sensor traffic, publish room state."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing
from datetime import UTC

import aiomqtt

from circadia.adapters.encoding import encode
from circadia.adapters.room_api import state_payload
from circadia.adapters.router import Router
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock, Engine, Journal
from circadia.config import Config, MqttSettings
from circadia.domain import State, TickEvent, ZigbeeBridgeAvailabilityEvent, zigbee_ready

_IDLE_TICK_INTERVAL_SECONDS = 0.5
_INITIAL_RETRY_SECONDS = 1
_MAX_RETRY_SECONDS = 30
_STABLE_SESSION_SECONDS = 30
_ONLINE = "online"
_OFFLINE = "offline"


class MqttGateway:
    """Own the broker connection, in both directions.

    Inbound messages become engine events; the engine publishes room state back through
    `publish`. While disconnected, state is dropped: every new session starts by
    republishing all rooms.
    """

    def __init__(self, config: Config, clock: Clock, log: Journal) -> None:
        self._config = config
        self._policies = config.policies()
        self._clock = clock
        self._log = log
        self._client: aiomqtt.Client | None = None

    async def publish(self, room: str, state: State) -> None:
        if self._client is None:
            return
        payload = state_payload(
            state,
            zigbee_is_ready=zigbee_ready(self._policies[room], state),
            observed=self._clock.local().astimezone(UTC),
            elapsed=self._clock.elapsed(),
        )
        topic = f"{MqttTopic.ROOM_PREFIX}{room}{MqttTopic.STATE_SUFFIX}"
        await _retain(self._client, topic, encode(payload))

    async def run(self, engine: Engine, settings: MqttSettings) -> None:
        """Serve the engine until cancelled, reconnecting with exponential backoff."""
        retry_seconds = _INITIAL_RETRY_SECONDS
        while True:
            started = self._clock.elapsed()
            try:
                await self._connect(engine, settings)
            except aiomqtt.MqttError as error:
                self._log.record("mqtt_disconnected", "", error=str(error))
            if self._clock.elapsed() - started > _STABLE_SESSION_SECONDS:
                retry_seconds = _INITIAL_RETRY_SECONDS
            await asyncio.sleep(retry_seconds)
            retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)

    async def _connect(self, engine: Engine, settings: MqttSettings) -> None:
        async with _broker_client(settings) as client:
            try:
                await self._session(client, engine)
            except asyncio.CancelledError:
                # The broker sends the last will only after an unclean disconnect.
                await _retain(client, MqttTopic.STATUS, _OFFLINE)
                raise

    async def _session(self, client: aiomqtt.Client, engine: Engine) -> None:
        self._client = client
        try:
            await client.subscribe(MqttTopic.ZIGBEE_FILTER, qos=1)
            await client.subscribe(MqttTopic.ROOM_INTENT_FILTER, qos=1)
            for room, state in engine.states.items():
                await self.publish(room, state)
            await _retain(client, MqttTopic.STATUS, _ONLINE)
            # Discovery starts over each session: the broker redelivers the retained inventory.
            await self._consume(client, Router(self._config), engine)
        finally:
            self._client = None
            # Without the broker no sensor can be trusted, as if the Zigbee bridge were down.
            await engine.broadcast(ZigbeeBridgeAvailabilityEvent(online=False))

    async def _consume(self, client: aiomqtt.Client, router: Router, engine: Engine) -> None:
        inbox = _messages_then_ticks(client, idle_seconds=_IDLE_TICK_INTERVAL_SECONDS)
        async with aclosing(inbox):
            async for item in inbox:
                if isinstance(item, TickEvent):
                    await engine.broadcast(item)
                else:
                    await self._dispatch(item, router, engine)

    async def _dispatch(self, message: aiomqtt.Message, router: Router, engine: Engine) -> None:
        topic = str(message.topic)
        try:
            if not isinstance(message.payload, (bytes, bytearray)):
                raise ValueError("Expected a byte payload")
            events = router.decode(topic, bytes(message.payload), message.retain)
        except (ValueError, OverflowError, RecursionError) as exc:
            self._log.record("invalid_payload", "", topic=topic, error=str(exc))
            return
        for room, event in events:
            await engine.handle(room, event)


def _broker_client(settings: MqttSettings) -> aiomqtt.Client:
    return aiomqtt.Client(
        settings.host,
        settings.port,
        username=settings.username,
        password=settings.password.get_secret_value(),
        identifier="circadia-engine",
        will=aiomqtt.Will(MqttTopic.STATUS, _OFFLINE, qos=1, retain=True),
    )


async def _messages_then_ticks(
    client: aiomqtt.Client, *, idle_seconds: float
) -> AsyncGenerator[aiomqtt.Message | TickEvent]:
    """Deliver queued MQTT messages before checking room deadlines.

    Emit a tick when the queue drains and every `idle_seconds` while it stays empty.
    """
    messages = client.messages
    # One read stays pending across idle timeouts: cancelling a read could drop a message
    # it had already taken off the queue.
    pending = asyncio.create_task(anext(messages))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=idle_seconds)
            if done:
                yield pending.result()
                pending = asyncio.create_task(anext(messages))
            if len(messages) == 0 and not pending.done():
                yield TickEvent()
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


async def _retain(client: aiomqtt.Client, topic: str, payload: str) -> None:
    await client.publish(topic, payload, qos=1, retain=True)
