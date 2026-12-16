"""The other side of Circadia's MQTT interface: follow the room states, send room requests."""

import asyncio

import aiomqtt
from pydantic import TypeAdapter

from circadia.adapters.mqtt import broker_client
from circadia.adapters.room_api import StatePayload, intent_payload
from circadia.adapters.status import room_status
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock, Journal, correlation_id
from circadia.config import Config, MqttSettings
from circadia.domain import RoomRequest
from server.application.home_control import RequestNotDelivered
from server.application.home_view import HomeView

_CLIENT_ID = "circadia-api-rooms"
_STATES = f"{MqttTopic.ROOM_PREFIX}+{MqttTopic.STATE_SUFFIX}"
_STATE = TypeAdapter(StatePayload)
_INITIAL_RETRY_SECONDS = 1
_MAX_RETRY_SECONDS = 30


class RoomClient:
    """Pass the state that the engine publishes for each room on to the view.

    Requests need a live connection. Without one they fail at once instead of waiting,
    because a scene that arrives minutes later would surprise everyone in the room.
    """

    def __init__(self, config: Config, view: HomeView, clock: Clock, journal: Journal) -> None:
        self._config = config
        self._view = view
        self._clock = clock
        self._journal = journal
        self._client: aiomqtt.Client | None = None

    async def run(self, settings: MqttSettings) -> None:
        """Follow the room states until cancelled, reconnecting with growing delays."""
        retry_seconds = _INITIAL_RETRY_SECONDS
        while True:
            try:
                async with broker_client(settings, identifier=_CLIENT_ID) as client:
                    await client.subscribe(_STATES, qos=1)
                    self._client = client
                    retry_seconds = _INITIAL_RETRY_SECONDS
                    async for message in client.messages:
                        self._receive(message)
            except aiomqtt.MqttError as exc:
                self._journal.record("room_client_disconnected", "", error=str(exc))
            finally:
                self._client = None
            await asyncio.sleep(retry_seconds)
            retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)

    async def send(self, room: str, request: RoomRequest) -> None:
        client = self._client
        if client is None:
            raise RequestNotDelivered("The MQTT broker is not connected")
        topic = f"{MqttTopic.ROOM_PREFIX}{room}{MqttTopic.INTENT_SUFFIX}"
        try:
            await client.publish(
                topic, intent_payload(request, correlation_id=correlation_id.get()), qos=1
            )
        except aiomqtt.MqttError as exc:
            raise RequestNotDelivered(str(exc)) from exc

    def _receive(self, message: aiomqtt.Message) -> None:
        room = str(message.topic).removeprefix(MqttTopic.ROOM_PREFIX)
        room = room.removesuffix(MqttTopic.STATE_SUFFIX)
        payload = message.payload
        # The engine clears the retained state of a room it no longer serves.
        if room not in self._config.rooms or not isinstance(payload, (bytes, bytearray, str)):
            return
        if not payload:
            return
        try:
            status = room_status(
                self._config, room, _STATE.validate_json(payload), self._clock.local()
            )
        except ValueError as exc:  # Includes pydantic's ValidationError.
            self._journal.record("invalid_room_state", room, error=str(exc))
            return
        self._view.report_room(room, status)
