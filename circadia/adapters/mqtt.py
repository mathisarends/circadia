import asyncio
from datetime import UTC, timedelta

import aiomqtt

from circadia.adapters.common import encode
from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import Router
from circadia.application import Clock, Engine, Journal
from circadia.config import Config, MqttSettings
from circadia.domain import Availability, State, Tick

_POLL_INTERVAL_SECONDS = 0.5


class MqttPublisher:
    def __init__(self, config: Config, clock: Clock) -> None:
        self._config = config
        self._clock = clock
        self.client: aiomqtt.Client | None = None

    async def publish(self, room: str, state: State) -> None:
        if self.client is not None:
            now = self._clock.elapsed()
            observed = self._clock.local().astimezone(UTC)

            def timestamp(deadline: float | None) -> str | None:
                if deadline is None:
                    return None
                return (observed + timedelta(seconds=deadline - now)).isoformat()

            payload = {
                "observed_at": observed.isoformat(),
                "occupied": state.occupied,
                "light_on": state.light_on,
                "scene": state.scene,
                "lux": state.lux,
                "bridge": state.bridge,
                "online": state.online,
                "battery": state.battery,
                "ready": state.bridge and self._config.rooms[room].sensors.keys() <= state.online,
                "off_at": timestamp(state.off_at),
                "override_until": timestamp(state.override_until),
            }
            await self.client.publish(
                f"{MqttTopic.ROOM_PREFIX}{room}{MqttTopic.STATE_SUFFIX}",
                encode(payload),
                qos=1,
                retain=True,
            )


async def connect(
    config: Config,
    engine: Engine,
    publisher: MqttPublisher,
    log: Journal,
    *,
    settings: MqttSettings,
) -> None:
    delay = 1
    while True:
        started = asyncio.get_running_loop().time()
        try:
            async with aiomqtt.Client(
                settings.host,
                settings.port,
                username=settings.username,
                password=settings.password.get_secret_value(),
                identifier="circadia-engine",
                will=aiomqtt.Will(MqttTopic.STATUS, "offline", qos=1, retain=True),
            ) as client:
                try:
                    await _session(client, config, engine, publisher, log)
                except asyncio.CancelledError:
                    await client.publish(MqttTopic.STATUS, "offline", qos=1, retain=True)
                    raise
        except aiomqtt.MqttError as error:
            log.record("mqtt_disconnected", "", error=str(error))
        if asyncio.get_running_loop().time() - started > 30:
            delay = 1
        await asyncio.sleep(delay)
        delay = min(30, delay * 2)


async def _consume(client: aiomqtt.Client, router: Router, engine: Engine, log: Journal) -> None:
    messages = client.messages
    pending = asyncio.create_task(anext(messages))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=_POLL_INTERVAL_SECONDS)
            if done:
                message = pending.result()
                await _dispatch(message, router, engine, log)
                pending = asyncio.create_task(anext(messages))
            # Drain queued availability and motion before acting on an old deadline.
            if not messages and not pending.done():
                for room in engine.states:
                    await engine.handle(room, Tick())
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


async def _dispatch(message: aiomqtt.Message, router: Router, engine: Engine, log: Journal) -> None:
    try:
        if not isinstance(message.payload, (bytes, bytearray)):
            raise ValueError("Expected a byte payload")
        events = router.decode(str(message.topic), bytes(message.payload), message.retain)
    except (ValueError, OverflowError, RecursionError) as exc:
        log.record("invalid_payload", "", topic=str(message.topic), error=str(exc))
        return
    for room, event in events:
        await engine.handle(room, event)


async def _session(
    client: aiomqtt.Client, config: Config, engine: Engine, publisher: MqttPublisher, log: Journal
) -> None:
    publisher.client = client
    try:
        await client.subscribe(MqttTopic.ZIGBEE_FILTER, qos=1)
        await client.subscribe(MqttTopic.ROOM_INTENT_FILTER, qos=1)
        for room, state in engine.states.items():
            await publisher.publish(room, state)
        await client.publish(MqttTopic.STATUS, "online", qos=1, retain=True)
        await _consume(client, Router(config), engine, log)
    finally:
        publisher.client = None
        for room in engine.states:
            await engine.handle(room, Availability(None, False))
