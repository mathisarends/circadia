"""Circadia's own MQTT interface: room requests in, room state out."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from enum import StrEnum
from typing import TypedDict

from pydantic import BaseModel, ConfigDict, Field

from circadia.adapters.topics import MqttTopic
from circadia.application import Delivery
from circadia.config import Config
from circadia.domain import (
    ContextEvent,
    ModeEvent,
    OffRequestedEvent,
    PauseAutomaticScenesEvent,
    Policy,
    ResumeAutomaticScenesEvent,
    RoomRequest,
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


class StatePayload(TypedDict):
    observed_at: str
    occupied: bool | None
    light_on: bool | None
    scene: str | None
    lux: float | None
    bridge: bool
    online: frozenset[str]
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


class RequestDecoder:
    def __init__(self, config: Config) -> None:
        self._config = config

    def decode(
        self, topic: str, data: bytes, retained: bool = False, *, received_at: float | None = None
    ) -> list[Delivery]:
        room_topic = topic.removeprefix(MqttTopic.ROOM_PREFIX)
        if retained or not room_topic.endswith(MqttTopic.INTENT_SUFFIX):
            return []
        room = room_topic.removesuffix(MqttTopic.INTENT_SUFFIX)
        if "/" in room:
            return []
        if room not in self._config.rooms:
            raise ValueError(f"Unknown room {room}")
        request = _IntentRequest.model_validate_json(data)
        settings = self._config.rooms[room].settings
        if request.action is _IntentAction.CONTEXT:
            supplied = request.model_fields_set - {"correlation_id"}
            if supplied != {"action", "source", "state"} or not request.source:
                raise ValueError("A context request needs source and state")
            spec = settings.contexts.get(request.source)
            if not spec or not request.state or request.state not in spec.states:
                raise ValueError(f"Unknown context source or state in {room}")
            return [(room, ContextEvent(request.source, request.state, received_at))]
        if {"state", "source"} & request.model_fields_set:
            raise ValueError("Unexpected context fields")
        if request.action is _IntentAction.MODE:
            if request.scene is not None or "mode" not in request.model_fields_set:
                raise ValueError("A mode request needs a mode name or null")
            if request.mode is not None and request.mode not in settings.modes:
                raise ValueError(f"Unknown mode {request.mode} in {room}")
            return [(room, ModeEvent(request.mode))]
        if request.mode is not None:
            raise ValueError("Unexpected mode")
        if request.action is _IntentAction.SCENE:
            if request.scene is None or request.scene not in self._config.rooms[room].scenes:
                raise ValueError("Unknown scene")
            return [(room, SceneRequestedEvent(request.scene))]
        if request.scene is not None:
            raise ValueError("Unexpected scene")
        if request.action is _IntentAction.OFF:
            return [(room, OffRequestedEvent())]
        if request.action is _IntentAction.PAUSE_AUTOMATIC_SCENES:
            return [(room, PauseAutomaticScenesEvent())]
        return [(room, ResumeAutomaticScenesEvent())]


def intent_payload(request: RoomRequest, *, correlation_id: str | None = None) -> bytes:
    """Write a request the way RequestDecoder reads it."""
    match request:
        case SceneRequestedEvent(scene=scene):
            intent = _IntentRequest(action=_IntentAction.SCENE, scene=scene)
        case ModeEvent(mode=mode):
            intent = _IntentRequest(action=_IntentAction.MODE, mode=mode)
        case OffRequestedEvent():
            intent = _IntentRequest(action=_IntentAction.OFF)
        case PauseAutomaticScenesEvent():
            intent = _IntentRequest(action=_IntentAction.PAUSE_AUTOMATIC_SCENES)
        case ResumeAutomaticScenesEvent():
            intent = _IntentRequest(action=_IntentAction.RESUME_AUTOMATIC_SCENES)
    if correlation_id is not None:
        intent.correlation_id = correlation_id
    return intent.model_dump_json(exclude_unset=True).encode()


def state_payload(
    state: State, *, policy: Policy, zigbee_is_ready: bool, observed: datetime, elapsed: float
) -> StatePayload:
    """Describe a room to observers, with monotonic deadlines as wall-clock timestamps."""

    def wall_time(deadline: float | None) -> str | None:
        if deadline is None:
            return None
        return (observed + timedelta(seconds=deadline - elapsed)).isoformat()

    vacancy_deadline = wall_time(state.vacancy_deadline)
    turn_off_retry_at = wall_time(state.turn_off_retry_at)
    paused_until = wall_time(state.automatic_scenes_paused_until)
    ambient = state.context.ambient
    winner = state.context.inputs.winner
    levels = None if state.manual_override else state.context.control.applied
    source = winner.source if winner else None
    if state.context.mode and not winner:
        source = "intent"
    return {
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
        "reconcile_at": wall_time(state.context.recovery.at if state.context.recovery else None),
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
        # Existing subscribers use these field names and the combined deadline.
        "ready": zigbee_is_ready,
        "off_at": vacancy_deadline if vacancy_deadline is not None else turn_off_retry_at,
        "override_until": paused_until,
    }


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
