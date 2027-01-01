from datetime import UTC, timedelta
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from circadia import heating, thermostats
from circadia.adapters.encoding import encode
from circadia.adapters.feed import Feed
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock
from circadia.config import Config, Temperature, Wait


class _Action(StrEnum):
    SET_TEMPERATURE = "set_temperature"
    CLEAR_OVERRIDE = "clear_override"


class _SetTemperature(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[_Action.SET_TEMPERATURE]
    temperature: Temperature
    duration: Annotated[Wait, Field(le=86400)]


class _Resume(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[_Action.CLEAR_OVERRIDE]


_REQUEST_ADAPTER = TypeAdapter(
    Annotated[_SetTemperature | _Resume, Field(discriminator="action")]
)


class HeatingApi:
    def __init__(self, feed: Feed, clock: Clock, *, control: bool) -> None:
        self.inbox = thermostats.Inbox()
        self._clock = clock
        self._feed = feed
        self._control = control
        self._aliases: dict[str, dict[str, str]] = {}
        self._states: dict[str, heating.State] = {}

    def rebind(self, config: Config) -> None:
        for room in self._aliases.keys() - config.heating.keys():
            self._feed.remove(_state_topic(room))
            del self._states[room]
            del self._aliases[room]
        for room, policy in config.heating.items():
            devices = config.home.rooms[room].thermostats
            self._aliases[room] = {
                alias: item.zigbee for alias, item in devices.items()
            }
            state = self._states.get(room, heating.State())
            self.report(
                room, state, heating.target_at(policy, state, self._clock.local())
            )

    def request(self, topic: str, data: bytes) -> None:
        room = topic.removeprefix(MqttTopic.ROOMS).removesuffix(
            MqttTopic.HEATING_INTENT
        )
        if room not in self._aliases:
            raise ValueError(f"No heating configured in {room}")
        request = _REQUEST_ADAPTER.validate_json(data)
        now = self._clock.elapsed()
        if isinstance(request, _Resume):
            event = heating.OverrideEvent(None, now)
        else:
            event = heating.OverrideEvent(request.temperature, now + request.duration)
        self.inbox.put(room, event)

    def report(self, room: str, state: heating.State, target: heating.Target) -> None:
        self._states[room] = state
        observed = self._clock.local().astimezone(UTC)
        expires = None
        if state.hold and state.hold.remote and state.hold.until is not None:
            expires = observed + timedelta(
                seconds=state.hold.until - self._clock.elapsed()
            )
        devices = {}
        for alias, address in self._aliases[room].items():
            device = state.thermostats.get(address)
            measured = device.measured_at if device else None
            devices[alias] = {
                "online": state.bridge_online and device is not None and device.online,
                "switched_off": device.switched_off if device else None,
                "setpoint": device.temperature if device else None,
                "temperature": device.local_temperature if device else None,
                "measured_at": measured.astimezone(UTC).isoformat()
                if measured
                else None,
            }
        self._feed.retain(
            _state_topic(room),
            encode(
                {
                    "observed_at": observed.isoformat(),
                    "control": self._control,
                    "bridge": state.bridge_online,
                    "away": state.away,
                    "mode": target.reason,
                    "target_temperature": target.temperature,
                    "override_until": expires.isoformat() if expires else None,
                    "thermostats": devices,
                }
            ),
        )


def _state_topic(room: str) -> str:
    return f"{MqttTopic.ROOMS}{room}/heating/state"
