from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from circadia.adapters.topics import MqttTopic
from circadia.application import Delivery
from circadia.config import Config
from circadia.domain import (
    ContextEvent,
    Event,
    ModeEvent,
    OffRequestedEvent,
    PauseAutomaticScenesEvent,
    Policy,
    ResumeAutomaticScenesEvent,
    SceneRequestedEvent,
    State,
    reason,
)


class _ManualLamp(TypedDict):
    properties: list[str]
    until: str | None
    release: str


class _LampRule(TypedDict):
    rule: str
    scene: str | None


class ClimateReport(TypedDict):
    temperature: float | None
    temperature_at: str | None
    humidity: float | None
    indoor_g_m3: float | None
    outdoor_g_m3: float | None
    advice: str


class _StateFields(TypedDict):
    climate: NotRequired[ClimateReport]
    observed_at: str
    occupied: bool | None
    light_on: bool | None
    scene: str | None
    lux: float | None
    bridge: bool
    battery: Mapping[str, float]
    ready: bool
    off_at: str | None
    override_until: str | None
    zigbee_ready: bool
    vacancy_deadline: str | None
    turn_off_retry_at: str | None
    automatic_scenes_paused_until: str | None
    manual_override: bool
    reason: str
    mode: str | None
    mode_source: str | None
    mode_expires_at: str | None
    adaptive_brightness: float | None
    adaptive_kelvin: int | None
    adaptive_at: str | None
    manual_until: str | None
    manual_lights: dict[str, _ManualLamp]
    lamp_rules: dict[str, _LampRule]
    fading_until: str | None
    ambient_lux: float | None
    ambient_at: str | None
    ambient_sensor: str | None
    active_sensors: list[str]
    unreachable_lights: list[str]
    reconcile_at: str | None


class StatePayload(_StateFields):
    online: frozenset[str]


class RoomReport(_StateFields):
    online: list[str]


@dataclass(frozen=True, slots=True)
class Request:
    room: str
    event: Event
    correlation_id: str | None


class RequestDecoder:
    def __init__(self, config: Config) -> None:
        self._config = config

    def decode(
        self,
        topic: str,
        data: bytes,
        *,
        retained: bool = False,
        received_at: float | None = None,
    ) -> list[Delivery]:
        request = self.request(topic, data, retained=retained, received_at=received_at)
        if request is None:
            return []
        return [(request.room, request.event)]

    def request(
        self,
        topic: str,
        data: bytes,
        *,
        retained: bool = False,
        received_at: float | None = None,
    ) -> Request | None:
        room = _addressed_room(topic)
        if retained or room is None:
            return None
        if room not in self._config.rooms:
            raise ValueError(f"Unknown room {room}")
        request = _IntentRequest.model_validate_json(data)
        event = self._event(room, request, received_at)
        return Request(room, event, request.correlation_id)

    def _event(
        self, room: str, request: _IntentRequest, received_at: float | None
    ) -> Event:
        if request.action is _IntentAction.CONTEXT:
            return self._context(room, request, received_at)
        if {"state", "source"} & request.model_fields_set:
            raise ValueError("Unexpected context fields")
        if request.action is _IntentAction.MODE:
            return self._mode(room, request)
        if request.mode is not None:
            raise ValueError("Unexpected mode")
        if request.action is _IntentAction.SCENE:
            return self._scene(room, request)
        if request.scene is not None:
            raise ValueError("Unexpected scene")
        if request.action is _IntentAction.OFF:
            return OffRequestedEvent()
        if request.action is _IntentAction.PAUSE_AUTOMATIC_SCENES:
            return PauseAutomaticScenesEvent()
        return ResumeAutomaticScenesEvent()

    def _context(
        self, room: str, request: _IntentRequest, received_at: float | None
    ) -> ContextEvent:
        supplied = request.model_fields_set - {"correlation_id"}
        if supplied != {"action", "source", "state"} or not request.source:
            raise ValueError("A context request needs source and state")
        spec = self._config.rooms[room].settings.contexts.get(request.source)
        if not spec or not request.state or request.state not in spec.states:
            raise ValueError(f"Unknown context source or state in {room}")
        return ContextEvent(request.source, request.state, received_at)

    def _mode(self, room: str, request: _IntentRequest) -> ModeEvent:
        if request.scene is not None or "mode" not in request.model_fields_set:
            raise ValueError("A mode request needs a mode name or null")
        modes = self._config.rooms[room].settings.modes
        if request.mode is not None and request.mode not in modes:
            raise ValueError(f"Unknown mode {request.mode} in {room}")
        return ModeEvent(request.mode)

    def _scene(self, room: str, request: _IntentRequest) -> SceneRequestedEvent:
        if (
            request.scene is None
            or request.scene not in self._config.rooms[room].scenes
        ):
            raise ValueError("Unknown scene")
        return SceneRequestedEvent(request.scene)


def state_payload(
    state: State,
    *,
    policy: Policy,
    zigbee_is_ready: bool,
    observed: datetime,
    elapsed: float,
) -> StatePayload:
    def wall_time(deadline: float | None) -> str | None:
        if deadline is None:
            return None
        return (observed + timedelta(seconds=deadline - elapsed)).isoformat()

    vacancy_deadline = wall_time(state.vacancy_deadline)
    turn_off_retry_at = wall_time(state.turn_off_retry_at)
    paused_until = wall_time(state.automatic_scenes_paused_until)
    combined_off_at = (
        vacancy_deadline if vacancy_deadline is not None else turn_off_retry_at
    )
    ambient = state.context.ambient
    winner = state.context.inputs.winner
    levels = None if state.manual_override else state.context.control.applied
    source = winner.source if winner else None
    if state.context.mode and not winner:
        source = "intent"
    payload: StatePayload = {
        "reason": reason(policy, state, elapsed),
        "lamp_rules": _lamp_rules(policy, state, elapsed),
        "mode": state.context.mode,
        "mode_source": source,
        "mode_expires_at": wall_time(winner.ends_at if winner else None),
        "adaptive_brightness": levels.brightness if levels else None,
        "adaptive_kelvin": levels.kelvin if levels else None,
        "adaptive_at": wall_time(state.context.control.at),
        "manual_until": wall_time(state.context.manual_until),
        "manual_lights": {
            hold.light: {
                "properties": sorted(hold.properties),
                "until": wall_time(hold.until),
                "release": "vacancy or clear_override"
                if hold.until is None
                else "expiry, vacancy or clear_override",
            }
            for hold in state.context.holds
        },
        "unreachable_lights": sorted(state.context.unreachable_lights),
        "reconcile_at": wall_time(
            state.context.recovery.at if state.context.recovery else None
        ),
        "fading_until": wall_time(state.context.fading_until),
        "ambient_lux": ambient.lux if ambient else None,
        "ambient_at": wall_time(ambient.at) if ambient else None,
        "ambient_sensor": ambient.sensor if ambient else None,
        "active_sensors": sorted(
            key for key, active in state.readings.items() if active and state.occupied
        ),
        "observed_at": observed.isoformat(),
        "occupied": state.occupied,
        "light_on": state.light_on,
        "scene": state.applied_scene,
        "lux": state.lux,
        "bridge": state.zigbee_bridge_online,
        "online": state.online_sensors,
        "battery": state.battery,
        "zigbee_ready": zigbee_is_ready,
        "vacancy_deadline": vacancy_deadline,
        "turn_off_retry_at": turn_off_retry_at,
        "automatic_scenes_paused_until": paused_until,
        "manual_override": state.manual_override,
        "ready": zigbee_is_ready,
        "off_at": combined_off_at,
        "override_until": paused_until,
    }
    if policy.climate:
        climate = state.climate.refresh(policy.climate, elapsed, None)
        inside = climate.inside
        payload["climate"] = {
            "temperature": inside.temperature.value if inside.temperature else None,
            "temperature_at": wall_time(
                inside.temperature.at if inside.temperature else None
            ),
            "humidity": inside.humidity.value if inside.humidity else None,
            "indoor_g_m3": inside.absolute,
            "outdoor_g_m3": climate.outside.absolute,
            "advice": climate.advice(policy.climate).value,
        }
    return payload


def _addressed_room(topic: str) -> str | None:
    room_topic = topic.removeprefix(MqttTopic.ROOM_PREFIX)
    if not room_topic.endswith(MqttTopic.INTENT_SUFFIX):
        return None
    room = room_topic.removesuffix(MqttTopic.INTENT_SUFFIX)
    return None if "/" in room else room


def _lamp_rules(policy: Policy, state: State, elapsed: float) -> dict[str, _LampRule]:
    scene = state.applied_scene
    if scene is None and state.context.holds and not state.manual_override:
        baseline = "no_scene"
    elif state.manual_override or scene is None:
        baseline = reason(policy, state, elapsed)
    elif state.context.mode and dict(policy.modes).get(state.context.mode) == scene:
        baseline = f"mode.{state.context.mode}"
    else:
        baseline = "schedule"
    result: dict[str, _LampRule] = {
        key: {"rule": baseline, "scene": scene} for key in policy.lights
    }
    if scene is not None and not state.manual_override:
        for choice in state.context.zones.applied:
            result[choice.light] = {"rule": choice.rule, "scene": choice.scene}
    for hold in state.context.holds:
        result[hold.light] = {"rule": "manual", "scene": None}
    return result


class _IntentAction(StrEnum):
    CONTEXT = "context"
    OFF = "off"
    MODE = "mode"
    SCENE = "scene"
    PAUSE_AUTOMATIC_SCENES = "set_override"
    RESUME_AUTOMATIC_SCENES = "clear_override"


class _IntentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: _IntentAction
    correlation_id: str | None = Field(default=None, min_length=1, max_length=128)
    scene: str | None = None
    mode: str | None = None
    source: str | None = None
    state: str | None = None
