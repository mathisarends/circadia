"""The other side of Circadia's MQTT interface: follow the room states, send room requests."""

import asyncio
from datetime import datetime

import aiomqtt
from pydantic import TypeAdapter

from circadia.adapters.mqtt import broker_client
from circadia.adapters.room_api import StatePayload, intent_payload
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock, Journal, correlation_id
from circadia.config import Config, MqttSettings
from circadia.domain import RoomRequest
from circadia.home_control import RequestNotDelivered
from circadia.home_view import HomeView
from circadia.status import RoomStatus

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


def room_status(config: Config, room: str, state: StatePayload, now: datetime) -> RoomStatus:
    settings = config.rooms[room].settings
    sensors = {sensor.zigbee: name for name, sensor in settings.sensors.items()}
    lamps = config.lamp_names(room)
    return RoomStatus(
        reason=state["reason"],
        observed_at=_time(state["observed_at"]),
        occupied=state["occupied"],
        light_on=state["light_on"],
        scene=state["scene"],
        mode=state["mode"],
        lux=state["lux"],
        manual_override=state["manual_override"],
        off_at=_time(state["off_at"]),
        automatic_scenes_paused_until=_time(state["automatic_scenes_paused_until"]),
        active_sensors=tuple(sensors.get(key, key) for key in state["active_sensors"]),
        unreachable_lamps=frozenset(
            lamps[key] for key in state["unreachable_lights"] if key in lamps
        ),
        next_change=config.rooms[room].policy.next_change(now),
    )


def _time(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)
