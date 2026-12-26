from collections.abc import Mapping
from datetime import date
from typing import Required, TypedDict

from pydantic import BaseModel

from circadia.config import (
    AdaptiveRange,
    Config,
    Context,
    HueVariant,
    Light,
    PhaseLight,
    duration,
    light_scenes,
)


class _ContextReport(TypedDict):
    states: Mapping[str, str | None]
    priority: int
    debounce: str
    ttl: str


class _RuleReport(TypedDict):
    at: str
    scene: str
    after: str
    phases: list[str]
    lamps: list[str]


class _Range(TypedDict):
    dark: dict[str, float | str]
    bright: dict[str, float | str]


class _AdaptiveSettings(_Range):
    interval: str
    phases: dict[str, _Range]


type _Scene = dict[str, float | str] | dict[str, dict[str, float | str]]


class _HeatingReport(TypedDict):
    schedule: dict[str, float]
    away: float | None
    away_after: str
    manual_override: str | None
    lower_early: str
    thermostats: dict[str, dict[str, str]]


class _Overview(TypedDict, total=False):
    heating: _HeatingReport
    room: Required[str]
    name: Required[str]
    date: Required[str]
    schedule: dict[str, str]
    turn_on_when: str
    dark_below_lux: float
    hysteresis_lux: float
    turn_off_after: str
    transitions: dict[str, str]
    manual_override: str
    pause_for: str
    modes: dict[str, str]
    contexts: dict[str, _ContextReport]
    rules: list[_RuleReport]
    lamps: dict[str, dict[str, str]]
    sensors: dict[str, dict[str, str]]
    scenes: dict[str, _Scene]
    profile: str
    bright_above_lux: float | None
    adaptive: _AdaptiveSettings
    wake_up: dict[str, str]


def overview(config: Config, name: str, day: date) -> _Overview:
    report: _Overview = {
        "room": name,
        "name": config.home.rooms[name].name or name,
        "date": day.isoformat(),
    }
    if name in config.heating:
        plan = config.heating[name]
        report["heating"] = {
            "schedule": {at.isoformat(): value for at, value in plan.schedule_on(day)},
            "away": plan.away_temperature,
            "away_after": duration(plan.away_after_seconds),
            "manual_override": duration(plan.manual_seconds)
            if plan.manual_seconds
            else None,
            "lower_early": duration(plan.lower_early_seconds),
            "thermostats": {
                key: _entry_with_name(config, device, "zigbee")
                for key, device in config.home.rooms[name].thermostats.items()
            },
        }
    if name not in config.rooms:
        return report
    room = config.rooms[name]
    settings, policy = room.settings, room.policy
    schedule = {
        start.isoformat("minutes"): scene for start, scene in policy.schedule_on(day)
    }
    lamps = config.lamp_names(name)
    used = {
        *schedule.values(),
        *settings.modes.values(),
        *(rule.scene for rule in settings.rules),
    }
    report.update(
        {
            "schedule": schedule,
            "turn_on_when": settings.turn_on_when,
            "dark_below_lux": settings.dark_below_lux,
            "hysteresis_lux": settings.hysteresis_lux,
            "turn_off_after": duration(settings.turn_off_after),
            "transitions": {
                "enter": duration(settings.transitions.enter),
                "phase_change": duration(settings.transitions.phase_change),
                "leave": duration(settings.transitions.leave),
                "warn": duration(settings.transitions.warn),
            },
            "manual_override": settings.manual_override
            if isinstance(settings.manual_override, str)
            else duration(settings.manual_override),
            "pause_for": duration(settings.pause_for),
            "modes": dict(settings.modes),
            "contexts": {
                key: _context(context) for key, context in settings.contexts.items()
            },
            "rules": [
                {
                    "at": rule.at,
                    "scene": rule.scene,
                    "after": duration(rule.after),
                    "phases": list(rule.phases or config.home.phases),
                    "lamps": [lamps[light] for light in zone.lights],
                }
                for rule, zone in zip(settings.rules, policy.rules.zones, strict=True)
            ],
            "lamps": {
                key: _entry_with_name(config, lamp, "hue")
                for key, lamp in settings.lamps.items()
            },
            "sensors": {
                key: _entry_with_name(config, sensor, "zigbee")
                for key, sensor in settings.sensors.items()
            },
            "scenes": {
                scene: _scene(config, name, scene)
                for scene in room.scenes
                if scene in used
            },
        }
    )
    if settings.profile:
        report["profile"] = settings.profile
    if settings.adaptive is not None:
        report["bright_above_lux"] = settings.bright_above_lux
        report["adaptive"] = {
            **_range(settings.adaptive),
            "interval": duration(settings.adaptive.interval),
            "phases": {
                phase: _range(limits)
                for phase, limits in settings.adaptive.phases.items()
            },
        }
    if settings.wake_up is not None:
        report["wake_up"] = {
            "after": settings.wake_up.after,
            "over": duration(settings.wake_up.over),
        }
    return report


def _context(context: Context) -> _ContextReport:
    return {
        "states": context.states,
        "priority": context.priority,
        "debounce": duration(context.debounce),
        "ttl": duration(context.ttl),
    }


def _range(limits: AdaptiveRange) -> _Range:
    return {"dark": _light(limits.dark), "bright": _light(limits.bright)}


def _scene(config: Config, room: str, scene: str) -> _Scene:
    settings = config.rooms[room].settings
    if scene in settings.hue_scenes:
        return {"hue": config.device_name(settings.hue_scenes[scene])}
    if scene in config.home.scenes:
        return _light(config.home.scenes[scene])
    lights = light_scenes(settings).get(scene, settings.scenes.get(scene, {}))
    match lights:
        case HueVariant():
            return lights.model_dump(exclude_defaults=True)
        case PhaseLight() if not lights.lamps:
            return _light(lights)
        case PhaseLight():
            return {
                key: _light(lights.lamps.get(key, lights)) for key in settings.lamps
            }
    return {key: _light(lights.get(key, Light(brightness=0))) for key in settings.lamps}


def _entry_with_name(config: Config, device: BaseModel, id_key: str) -> dict[str, str]:
    entry = device.model_dump(mode="json", exclude_none=True)
    return {**entry, id_key: config.device_name(entry[id_key])}


def _light(light: Light) -> dict[str, float | str]:
    return light.model_dump(exclude_none=True, exclude={"lamps"})
