from dataclasses import dataclass, replace
from datetime import datetime, time

from circadia.domain.climate import Advice, Air, ClimatePlan, Pulse
from circadia.domain.commands import ApplyScene, Dim, TurnOff, Undim
from circadia.domain.events import (
    AiringEvent,
    AirReportEvent,
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.domain.policy import OFF, Policy
from circadia.domain.scenes import active_scene
from circadia.domain.sensors import needs_light
from circadia.domain.state import Decision, State


def observe_air(plan: ClimatePlan, state: State, event: Event, now: float) -> State:
    climate = state.climate
    match event:
        case AiringEvent():
            climate = replace(climate, airing=event.active)
        case ZigbeeBridgeAvailabilityEvent(online=False):
            climate = replace(climate, inside=Air())
        case SensorAvailabilityEvent(online=False, sensor=sensor) if (
            sensor == plan.sensor
        ):
            climate = replace(climate, inside=Air())
        case AirReportEvent(sensor=sensor) if sensor is not None:
            if sensor != plan.sensor or not state.zigbee_bridge_online:
                return state
            if event.battery is not None:
                state = replace(state, battery={**state.battery, sensor: event.battery})
    report = event if isinstance(event, AirReportEvent) else None
    climate = climate.refresh(plan, now, report)
    return state.with_context(climate=climate)


def stop_signal(result: Decision, pulse: Pulse) -> Decision:
    state, command = result
    stopped = state.with_context(climate=replace(state.climate, pulse=None))
    if command is not None or state.adjusted_by_hand or not state.light_on:
        return stopped, command
    if pulse.daylight_scene:
        return stopped, TurnOff(0.2, temporary=True)
    return stopped, Undim(0.2) if pulse.step % 2 else None


@dataclass(frozen=True, slots=True)
class EntrySignal:
    policy: Policy
    plan: ClimatePlan
    now: float
    local: time | datetime

    def apply(self, before: State, event: Event, result: Decision) -> Decision:
        state, command = result
        climate = state.climate
        if climate.pulse:
            return self._continue(result, event, climate.pulse)
        if not isinstance(event, SensorReportEvent) or not event.active:
            return result
        if before.occupied or not state.occupied or self._quiet(state):
            return result
        if (
            self.now < climate.next_hint
            or climate.advice(self.plan) != Advice.VENTILATE
        ):
            return result
        if command is not None and not isinstance(command, ApplyScene):
            return result
        return self._start(state, command)

    def _start(self, state: State, command: ApplyScene | None) -> Decision:
        climate = state.climate
        pulse = Pulse(self.now + max(self.policy.transitions.enter_seconds, 0.5))
        if command is None and not state.light_on:
            if needs_light(self.policy, state, self.now):
                return state, command
            scene = active_scene(self.policy, state, self.local)
            state = replace(state, schedule_scene_at_last_write=scene)
            command = ApplyScene(scene, transition_seconds=0.2)
            pulse = Pulse(self.now + 0.5, daylight_scene=scene)
        climate = replace(climate, pulse=pulse)
        return state.with_context(climate=climate), command

    def _quiet(self, state: State) -> bool:
        hour = self.local.hour
        if hour < 7 or hour >= 23 or state.automatic_scenes_blocked:
            return True
        if state.adjusted_by_hand or state.context.mode or state.context.warning:
            return True
        scene = active_scene(self.policy, state, self.local)
        return (
            scene == OFF
            or scene in self.policy.transitions.faint_scenes
            or state.scene_write_pending
        )

    def _continue(self, result: Decision, event: Event, pulse: Pulse) -> Decision:
        state, command = result
        if command is not None or not state.light_on:
            return stop_signal(result, pulse)
        if (
            self._quiet(state)
            or not state.in_use
            or state.climate.advice(self.plan) != Advice.VENTILATE
        ):
            return stop_signal(result, pulse)
        if not isinstance(event, TickEvent) or self.now < pulse.at:
            return state, None
        stopped = state.with_context(climate=replace(state.climate, pulse=None))
        return self._advance(state, stopped, pulse)

    def _advance(self, state: State, stopped: State, pulse: Pulse) -> Decision:
        step = pulse.step
        notified = replace(stopped.climate, next_hint=self.now + self.plan.remind_after)
        if pulse.daylight_scene:
            if step == 2:
                return stopped.with_context(climate=notified), TurnOff(
                    0.2, temporary=True
                )
            action = Dim(0.05, 0.2) if step == 0 else Undim(0.2)
        else:
            if step == 3:
                return stopped.with_context(climate=notified), Undim(0.2)
            action = Dim(0.44, 0.2) if step % 2 == 0 else Undim(0.2)
        following = replace(pulse, step=step + 1, at=self.now + 0.45)
        return state.with_context(
            climate=replace(state.climate, pulse=following)
        ), action
