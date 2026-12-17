from dataclasses import replace

from circadia.domain.events import (
    LightAvailabilityEvent,
    SensorAvailabilityEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.domain.lighting import ZoneState
from circadia.domain.policy import Policy
from circadia.domain.state import Recovery, State

LIGHT_RECOVERY_SECONDS = 1


def zigbee_ready(policy: Policy, state: State) -> bool:
    """The Zigbee bridge and all activity sensors are known online."""
    return state.zigbee_bridge_online and policy.sensors <= state.online_sensors


def rebind(policy: Policy, state: State) -> State:
    """Forget what came from lamps and sensors that no longer belong to the room."""
    context = state.context
    sensors = policy.sensors | {policy.ambient.sensor}
    readings = {key: value for key, value in state.readings.items() if key in policy.sensors}
    recovery = context.recovery
    if recovery is not None:
        lights = recovery.lights.intersection(policy.lights)
        recovery = replace(recovery, lights=lights) if lights else None
    battery = {key: value for key, value in state.battery.items() if key in sensors}
    state = replace(
        state.with_context(
            holds=tuple(hold for hold in context.holds if hold.light in policy.lights),
            unreachable_lights=context.unreachable_lights.intersection(policy.lights),
            recovery=recovery,
            zones=ZoneState(),
        ),
        online_sensors=frozenset(key for key in state.online_sensors if key in sensors),
        battery=battery,
        # The lamps may be new, so write the scene of an occupied room again.
        schedule_scene_at_last_write=None,
    )
    if context.ambient is not None and context.ambient.sensor not in sensors:
        state = state.with_context(ambient=None, lux=None)
    if not any(readings.get(sensor) for sensor in policy.presence):
        # The detector that saw somebody may now belong to another room.
        state = _forget_occupancy(state)
    return replace(state, readings=readings)


def update_light_availability(state: State, event: LightAvailabilityEvent, now: float) -> State:
    missing = state.context.unreachable_lights
    recovery = state.context.recovery
    returned = recovery.lights if recovery else frozenset()
    if not event.online:
        if recovery and event.light in returned:
            remaining = returned - {event.light}
            recovery = Recovery(recovery.at, remaining) if remaining else None
        return state.with_context(unreachable_lights=missing | {event.light}, recovery=recovery)
    if event.light not in missing:
        return state
    # Several bulbs may reboot together. Let Hue finish publishing their startup values.
    return replace(
        state.with_context(
            unreachable_lights=missing - {event.light},
            recovery=Recovery(now + LIGHT_RECOVERY_SECONDS, returned | {event.light}),
        ),
        automatic_scene_retry_at=None,
        turn_off_retry_at=None,
    )


def update_zigbee_availability(
    policy: Policy, state: State, event: ZigbeeBridgeAvailabilityEvent | SensorAvailabilityEvent
) -> State:
    if not event.online and (
        isinstance(event, ZigbeeBridgeAvailabilityEvent) or event.sensor == policy.ambient.sensor
    ):
        state = state.with_context(control=replace(state.context.control, at=None))
    match event:
        case ZigbeeBridgeAvailabilityEvent(online=True):
            return replace(state, zigbee_bridge_online=True)
        case ZigbeeBridgeAvailabilityEvent(online=False):
            state = replace(state, zigbee_bridge_online=False, online_sensors=frozenset())
        case SensorAvailabilityEvent(sensor=sensor, online=True):
            return replace(state, online_sensors=state.online_sensors | {sensor})
        case SensorAvailabilityEvent(sensor=sensor, online=False):
            state = replace(state, online_sensors=state.online_sensors - {sensor})
            if sensor not in policy.sensors:
                return state.with_context(ambient=None, lux=None)
            present = policy.presence & state.online_sensors
            if any(state.readings.get(key) for key in present):
                # Losing another detector cannot invalidate a seated person's
                # last positive report. Forget negative evidence for shutdown.
                active = {key: True for key in present if state.readings.get(key)}
                return replace(state, readings=active, vacancy_deadline=None)
    return _forget_occupancy(state)


def _forget_occupancy(state: State) -> State:
    return replace(
        state,
        context=replace(state.context, ambient=None, leaving=False, lux=None),
        readings={},
        vacancy_deadline=None,
        # A sensor outage invalidates automatic vacancy decisions, but a user request still stands.
        turn_off_retry_at=state.turn_off_retry_at if state.scene_override == "manual_off" else None,
        occupied=None,
    )
