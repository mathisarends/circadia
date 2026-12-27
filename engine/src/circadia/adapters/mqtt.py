import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress
from datetime import UTC
from uuid import uuid4

import aiomqtt

from circadia.adapters.encoding import encode
from circadia.adapters.feed import Feed
from circadia.adapters.home_api import HomeApi
from circadia.adapters.room_api import RequestDecoder, state_payload
from circadia.adapters.timeline import PERSONAL_KINDS, Capture, Entry
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock, Engine, Journal, RoomInbox
from circadia.config import Config, MqttSettings
from circadia.domain import State, zigbee_ready

_IDLE_CHECK_INTERVAL_SECONDS = 0.5
_INITIAL_RETRY_SECONDS = 1
_MAX_RETRY_SECONDS = 30
_STABLE_SESSION_SECONDS = 30
_SYNC_TIMEOUT_SECONDS = 10
_ONLINE = "online"
_OFFLINE = "offline"
_CLEAR_RETAINED = ""


class MqttGateway:
    def __init__(
        self,
        config: Config,
        clock: Clock,
        log: Journal,
        *,
        capture: Capture | None = None,
        control_heating: bool = False,
    ) -> None:
        self.home = HomeApi(clock, control_heating=control_heating)
        self.home.rebind(config)
        self._initial: set[str] = set()
        self._capture = capture
        self._speakers = capture is not None and config.home.presence.accept_speakers
        self._rooms = frozenset(config.rooms)
        self._requests = RequestDecoder(config)
        self._engine: Engine | None = None
        self._clock = clock
        self._log = log
        self._client: aiomqtt.Client | None = None
        self._events: asyncio.Queue[Entry] = asyncio.Queue(maxsize=256)
        self._publish_error: aiomqtt.MqttError | None = None

    def notify(self, batch: list[Entry]) -> None:
        if self._client is None:
            return
        for entry in batch:
            if entry.event.payload.kind in PERSONAL_KINDS:
                continue
            if self._events.full():
                self._events.get_nowait()
            self._events.put_nowait(entry)

    async def rebind(self, config: Config) -> None:
        self.home.rebind(config)
        removed = self._rooms.difference(config.rooms)
        added = config.rooms.keys() - self._rooms
        self._rooms = frozenset(config.rooms)
        self._requests = RequestDecoder(config)
        speakers = self._capture is not None and config.home.presence.accept_speakers
        if speakers != self._speakers:
            self._speakers = speakers
            if self._client is not None:
                await self._subscription(self._client)
        if self._engine is not None:
            for room in added:
                await self.publish(room, self._engine.states[room])
        for room in removed:
            await self._retain_state(room, _CLEAR_RETAINED)

    async def publish(self, room: str, state: State) -> None:
        if self._client is None or self._engine is None:
            return
        if room not in self._rooms or room in self._initial:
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

    async def run(
        self, engine: Engine, inbox: RoomInbox, settings: MqttSettings
    ) -> None:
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
            if self._client is client:
                self._publish_error = error

    async def _connect(
        self, engine: Engine, inbox: RoomInbox, settings: MqttSettings
    ) -> None:
        async with _engine_client(settings) as client:
            try:
                await self._session(client, engine, inbox)
            except (asyncio.CancelledError, aiomqtt.MqttError):
                with suppress(aiomqtt.MqttError):
                    await _retain(client, MqttTopic.STATUS, _OFFLINE)
                raise

    async def _session(
        self, client: aiomqtt.Client, engine: Engine, inbox: RoomInbox
    ) -> None:
        feed = self.home.feed
        self._publish_error = None
        try:
            await self._reconcile(client, inbox)
            await client.subscribe(MqttTopic.ROOM_INTENT_FILTER, qos=1)
            await client.subscribe(MqttTopic.HEATING_FILTER, qos=1)
            if self._speakers:
                await self._subscription(client)
            self._initial = set(engine.states)
            self._client = client
            for room in tuple(engine.states):
                self._initial.remove(room)
                if room in engine.states:
                    await self.publish(room, engine.states[room])
                if self._publish_error is not None:
                    raise self._publish_error
            await feed.connect(client)
            await _retain(client, MqttTopic.STATUS, _ONLINE)
            stream = asyncio.create_task(self._stream(client))
            try:
                await self._consume(client, inbox)
            finally:
                stream.cancel()
                await asyncio.gather(stream, return_exceptions=True)
        finally:
            self._client = None
            self._initial.clear()
            feed.disconnect()
            self._events = asyncio.Queue(maxsize=256)

    async def _reconcile(self, client: aiomqtt.Client, inbox: RoomInbox) -> None:
        for topic in (
            MqttTopic.PEOPLE_FILTER,
            MqttTopic.CAPABILITIES_FILTER,
            MqttTopic.HEATING_STATE_FILTER,
            MqttTopic.SYNC,
        ):
            await client.subscribe(topic, qos=1)
        marker = uuid4().hex
        await client.publish(MqttTopic.SYNC, marker, qos=1, retain=False)
        try:
            async with asyncio.timeout(_SYNC_TIMEOUT_SECONDS):
                async for message in client.messages:
                    if str(message.topic) != MqttTopic.SYNC:
                        self._dispatch(message, inbox)
                    elif not message.retain and message.payload == marker.encode():
                        return
        except TimeoutError as exc:
            raise aiomqtt.MqttError("Missing broker echo on circadia/v1/sync") from exc
        raise aiomqtt.MqttError("Disconnected during snapshot reconciliation")

    async def _subscription(self, client: aiomqtt.Client) -> None:
        try:
            if self._speakers:
                await client.subscribe(MqttTopic.SPEAKER, qos=1)
            else:
                await client.unsubscribe(MqttTopic.SPEAKER)
        except aiomqtt.MqttError as exc:
            self._log.record(
                "speaker_subscription_failed", "", error=type(exc).__name__
            )

    async def _stream(self, client: aiomqtt.Client) -> None:
        while True:
            entry = await self._events.get()
            try:
                await client.publish(
                    MqttTopic.EVENTS, entry.model_dump_json(), qos=1, retain=False
                )
            except aiomqtt.MqttError as exc:
                self._log.record(
                    "timeline_publish_failed", "", error=type(exc).__name__
                )

    async def _consume(self, client: aiomqtt.Client, inbox: RoomInbox) -> None:
        messages = _messages_with_idle_checks(
            client, self.home.feed, idle_seconds=_IDLE_CHECK_INTERVAL_SECONDS
        )
        async with aclosing(messages):
            async for message in messages:
                if self._publish_error is not None:
                    raise self._publish_error
                if message is not None:
                    self._dispatch(message, inbox)

    def _dispatch(self, message: aiomqtt.Message, inbox: RoomInbox) -> None:
        topic = str(message.topic)
        if topic == MqttTopic.SPEAKER:
            self._recognition(message)
            return
        try:
            if not isinstance(message.payload, (bytes, bytearray)):
                raise ValueError("Expected a byte payload")
            if topic.startswith((MqttTopic.ROOMS, MqttTopic.PEOPLE)):
                self.home.receive(
                    topic, bytes(message.payload), retained=message.retain
                )
                return
            request = self._requests.request(
                topic,
                bytes(message.payload),
                retained=message.retain,
                received_at=self._clock.elapsed(),
            )
        except (ValueError, OverflowError, RecursionError) as exc:
            self._log.record("invalid_payload", "", topic=topic, error=str(exc))
            return
        if request is not None:
            request_id = request.correlation_id or str(uuid4())
            inbox.put(request.room, request.event, request_id=request_id)

    def _recognition(self, message: aiomqtt.Message) -> None:
        if message.retain or not self._speakers or self._capture is None:
            return
        try:
            if not isinstance(message.payload, (bytes, bytearray)):
                raise ValueError("Expected a byte payload")
            self._capture.speaker(bytes(message.payload), self._clock.local())
        except (ValueError, RecursionError, OverflowError):
            self._log.record("invalid_speaker_report", "")


def broker_client(
    settings: MqttSettings,
    *,
    identifier: str | None = None,
    will: aiomqtt.Will | None = None,
) -> aiomqtt.Client:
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
    client: aiomqtt.Client, feed: Feed, *, idle_seconds: float
) -> AsyncGenerator[aiomqtt.Message | None]:
    messages = client.messages
    pending = asyncio.create_task(anext(messages))
    changed = asyncio.create_task(feed.changed.wait())
    try:
        while True:
            done, _ = await asyncio.wait(
                {pending, changed},
                timeout=idle_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if changed in done:
                await feed.flush(client)
                changed = asyncio.create_task(feed.changed.wait())
            if pending not in done:
                yield None
                continue
            yield pending.result()
            pending = asyncio.create_task(anext(messages))
    finally:
        pending.cancel()
        changed.cancel()
        await asyncio.gather(pending, changed, return_exceptions=True)


async def _retain(client: aiomqtt.Client, topic: str, payload: str) -> None:
    await client.publish(topic, payload, qos=1, retain=True)
