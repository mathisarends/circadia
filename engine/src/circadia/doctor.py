from typing import TypedDict

from circadia.config import Config, HomeRoom
from circadia.reconcile import Inventory


class RoomHealth(TypedDict):
    room: str
    automated: bool
    lamps: int
    sensors: int
    issues: list[str]
    lights: dict[str, str]
    availability: dict[str, str]


class Diagnosis(TypedDict):
    rooms: list[RoomHealth]
    unassigned_sensors: list[dict[str, str]]
    unassigned_lamps: list[dict[str, str]]
    unconfigured_rooms: list[str]


def diagnose(config: Config, inventory: Inventory) -> Diagnosis:
    home = config.home
    names = home.ids.names()
    excluded = {str(item.hue or item.zigbee) for item in home.ignored.values()}
    for found in inventory.rooms:
        if str(found.id) in excluded:
            excluded.update(str(light) for light in found.lights)
    reports = []
    for key, room in home.rooms.items():
        health = _room_health(key, config, inventory, names=names)
        reports.append(health)
        excluded.add(str(room.hue_room))
        excluded.update(str(lamp.hue) for lamp in room.lamps.values())
        excluded.update(sensor.zigbee for sensor in room.sensors.values())
        excluded.update(valve.zigbee for valve in room.thermostats.values())
    sensors = [
        {"name": d.name, "ieee": d.ieee, "detects": d.detects}
        for d in inventory.devices
        if d.detects and d.ieee not in excluded
    ]
    lamps = [
        {"name": light.name, "id": str(light.id)}
        for light in inventory.lights
        if light.dimmable and str(light.id) not in excluded
    ]
    rooms = [room.name for room in inventory.rooms if str(room.id) not in excluded]
    return Diagnosis(
        rooms=reports,
        unassigned_sensors=sensors,
        unassigned_lamps=lamps,
        unconfigured_rooms=rooms,
    )


def _room_health(
    key: str, config: Config, inventory: Inventory, *, names: dict[str, str]
) -> RoomHealth:
    room = config.home.rooms[key]
    issues = []
    hue = next((found for found in inventory.rooms if found.id == room.hue_room), None)
    if room.hue_room and not hue:
        issues.append("missing_hue_room")
    if key not in config.heating or room.lamps or room.sensors:
        if not room.lamps:
            issues.append("no_lamps")
        if not any(sensor.activity for sensor in room.sensors.values()):
            issues.append("no_detector")
    waits_for_dark = (
        key in config.rooms and config.rooms[key].settings.turn_on_when == "dark"
    )
    if waits_for_dark and not _measures_light(room, inventory):
        issues.append("no_lux_source")
    lamps = {str(light.id): light.available for light in inventory.lights}
    lights = {}
    for lamp in room.lamps.values():
        identifier = str(lamp.hue)
        name = names[identifier]
        lights[name] = _status(lamps, identifier)
        if lights[name] in ("missing", "offline"):
            issues.append(f"{lights[name]}_lamp: {name}")
        elif hue and lamp.hue not in hue.lights:
            issues.append(f"moved_lamp: {name}")
    states = _zigbee_health(room, inventory, names=names, issues=issues)
    return RoomHealth(
        room=key,
        automated=key in config.room_names,
        lamps=len(room.lamps),
        sensors=len(room.sensors),
        issues=issues,
        availability=states,
        lights=lights,
    )


def _zigbee_health(
    room: HomeRoom, inventory: Inventory, *, names: dict[str, str], issues: list[str]
) -> dict[str, str]:
    devices = {item.ieee: item.available for item in inventory.devices}
    states = {}
    for kind, equipment in (("sensor", room.sensors), ("thermostat", room.thermostats)):
        for device in equipment.values():
            name = names.get(device.zigbee, device.zigbee)
            states[name] = _status(devices, device.zigbee)
            if states[name] in ("missing", "offline"):
                issues.append(f"{states[name]}_{kind}: {name}")
    return states


def _measures_light(room: HomeRoom, inventory: Inventory) -> bool:
    lux = {device.ieee for device in inventory.devices if device.measures_light}
    return any(
        sensor.zigbee in lux or sensor.lux_field for sensor in room.sensors.values()
    )


def _status(devices: dict[str, bool | None], identifier: str) -> str:
    if identifier not in devices:
        return "missing"
    if devices[identifier] is None:
        return "unknown"
    return "online" if devices[identifier] else "offline"
