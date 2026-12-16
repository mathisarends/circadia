"""Everything that applies to one room, in the words of the YAML file."""

from collections.abc import Mapping
from datetime import date

from pydantic import BaseModel

from circadia.config import AdaptiveRange, Config, Context, Light, duration


def overview(config: Config, name: str, day: date) -> dict[str, object]:
    """Include what the room inherits, and write the schedule of one day as clock times."""
    room = config.rooms[name]
    settings, policy = room.settings, room.policy
    schedule = {start.isoformat("minutes"): scene for start, scene in policy.schedule_on(day)}
    lamps = config.lamp_names(name)
    used = {*schedule.values(), *settings.modes.values(), *(rule.scene for rule in settings.rules)}
    report: dict[str, object] = {
        "room": name,
        "name": room.label,
        "date": day.isoformat(),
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
        "contexts": {key: _context(context) for key, context in settings.contexts.items()},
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
        "lamps": {key: _named(config, lamp, "hue") for key, lamp in settings.lamps.items()},
        "sensors": {
            key: _named(config, sensor, "zigbee") for key, sensor in settings.sensors.items()
        },
        "scenes": {scene: _scene(config, name, scene) for scene in room.scenes if scene in used},
    }
    if settings.adaptive is not None:
        report["bright_above_lux"] = settings.bright_above_lux
        report["adaptive"] = {
            **_range(settings.adaptive),
            "interval": duration(settings.adaptive.interval),
            "phases": {phase: _range(limits) for phase, limits in settings.adaptive.phases.items()},
        }
    if settings.wake_up is not None:
        report["wake_up"] = {
            "after": settings.wake_up.after,
            "over": duration(settings.wake_up.over),
        }
    return report


def _context(context: Context) -> Mapping[str, object]:
    times = {"debounce": duration(context.debounce), "ttl": duration(context.ttl)}
    return {**context.model_dump(), **times}


def _range(limits: AdaptiveRange) -> dict[str, object]:
    return {"dark": _light(limits.dark), "bright": _light(limits.bright)}


def _scene(config: Config, room: str, scene: str) -> Mapping[str, object]:
    settings = config.rooms[room].settings
    if scene in settings.hue_scenes:
        return {"hue": _name(config, settings.hue_scenes[scene])}
    if scene in config.home.scenes:
        return _light(config.home.scenes[scene])
    lights = settings.scenes.get(scene, {})
    return {key: _light(lights.get(key, Light(brightness=0))) for key in settings.lamps}


def _named(config: Config, device: BaseModel, key: str) -> dict[str, object]:
    """A lamp or sensor as the file writes it, with its name instead of its ID."""
    entry = device.model_dump(mode="json", exclude_none=True)
    return {**entry, key: _name(config, entry[key])}


def _name(config: Config, identifier: object) -> str:
    return config.home.ids.names().get(str(identifier), str(identifier))


def _light(light: Light) -> dict[str, object]:
    return light.model_dump(exclude_none=True)
