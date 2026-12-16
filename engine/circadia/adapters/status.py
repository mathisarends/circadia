"""Translate Hue changes and MQTT state into the reports used by history and the live view."""

from datetime import datetime

from hueify import Color, LightEvent
from hueify.clip.models import Light

from circadia.adapters.room_api import StatePayload
from circadia.config import Config
from circadia.status import LampReport, RoomStatus

_MIREK_PER_KELVIN = 1_000_000


def lamp_report(state: Light | LightEvent) -> LampReport:
    kelvin = color = None
    temperature = state.color_temperature
    # In color mode the bridge marks the white temperature as invalid.
    mirek = temperature.mirek if temperature and temperature.mirek_valid is not False else None
    if mirek is not None:
        kelvin = round(_MIREK_PER_KELVIN / mirek)
    elif state.xy is not None:
        color = Color.from_xy(state.xy.x, state.xy.y).hex
    return LampReport(on=state.is_on, brightness=state.brightness, kelvin=kelvin, color=color)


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
