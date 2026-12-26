from typing import NamedTuple

from circadia.config import Home, Sensor
from circadia.reconcile import Changes, FoundSensor, SensorInventory


class AmbiguousSensorError(ValueError):
    def __init__(self, name: str, candidates: list[str]) -> None:
        self.candidates = sorted(candidates)
        super().__init__(
            f"Ambiguous sensor {name}. Choose an IEEE address: "
            f"{', '.join(self.candidates)}"
        )


class Assignment(NamedTuple):
    ieee: str
    previous: str | None
    changes: Changes


class _Binding(NamedTuple):
    room: str
    alias: str
    sensor: Sensor


def assignment(
    home: Home, inventory: SensorInventory, *, command: str, name: str, room: str | None
) -> Assignment:
    device = _find(home, inventory, name)
    address = device.ieee
    binding = _binding(home, address)
    previous = binding.room if binding else None
    ignored = [key for key, item in home.ignored.items() if item.zigbee == address]
    changes: dict[tuple[str, ...], object] = {}
    if room is not None and room not in home.rooms:
        raise ValueError(f"Unknown room {room}. Choose from {', '.join(home.rooms)}.")
    _check_command(command, previous, room)
    if room is not None and previous == room:
        return Assignment(address, previous, {})
    if binding:
        changes["rooms", binding.room, "sensors", binding.alias] = None
    if room is None:
        if not ignored:
            key = f"sensor_{address}"
            while key in home.ignored:
                key += "_"
            changes["ignored", key] = {"zigbee": address}
        if binding:
            changes["ids", "zigbee", home.ids.names()[address]] = None
    else:
        for key in ignored:
            changes["ignored", key] = None
        changes.update(_attach(home, room, device, binding=binding))
    return Assignment(address, previous, changes)


def _check_command(command: str, previous: str | None, room: str | None) -> None:
    if command == "assign" and previous is not None and previous != room:
        raise ValueError(f"Already assigned to {previous}. Use move.")
    if command == "move" and previous is None:
        raise ValueError("This sensor has no room. Use assign.")


def _find(home: Home, inventory: SensorInventory, name: str) -> FoundSensor:
    matches = {
        item.ieee: item for item in inventory.devices if name in (item.ieee, item.name)
    }
    pinned = home.ids.zigbee.get(name)
    if name in home.ids.zigbee.values():
        pinned = name
    if pinned and pinned not in matches:
        for device in inventory.devices:
            if device.ieee == pinned:
                matches[pinned] = device
        if pinned not in matches:
            matches[pinned] = FoundSensor(
                name=home.ids.names()[pinned], ieee=pinned, capabilities=()
            )
    if not matches:
        raise ValueError(f"Unknown sensor {name}. Run doctor or discover.")
    if len(matches) > 1:
        raise AmbiguousSensorError(name, list(matches))
    return next(iter(matches.values()))


def _binding(home: Home, address: str) -> _Binding | None:
    for key, room in home.rooms.items():
        if any(valve.zigbee == address for valve in room.thermostats.values()):
            raise ValueError(f"{address} is assigned to {key} as a thermostat.")
        for alias, sensor in room.sensors.items():
            if sensor.zigbee == address:
                return _Binding(key, alias, sensor)
    return None


def _attach(
    home: Home, key: str, device: FoundSensor, *, binding: _Binding | None
) -> Changes:
    room = home.rooms[key]
    label = home.ids.names().get(device.ieee, device.name)
    if home.ids.zigbee.get(label, device.ieee) != device.ieee:
        raise ValueError(
            f"{label} already identifies another device. Resolve the name in sync."
        )
    alias = device.alias(room.name or key, room.sensors)
    if binding:
        if binding.alias not in room.sensors:
            alias = binding.alias
        details = binding.sensor.model_dump(exclude_unset=True)
        details["zigbee"] = label
    else:
        if device.detects is None:
            raise ValueError(f"{label} reports no supported sensor capability.")
        details = {"zigbee": label, "detects": device.detects}
    return {
        ("rooms", key, "sensors", alias): details,
        ("ids", "zigbee", label): device.ieee,
    }
