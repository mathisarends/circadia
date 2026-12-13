"""Compare the rooms with the hardware and propose what to change."""

import re
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import BaseModel

from circadia.config import Address, Home, HomeRoom

type Changes = Mapping[tuple[str, ...], object]
type Choose = Callable[[str, tuple[str, ...], str | None], str | None]

_DARK_BELOW_LUX = 100


class FoundSensor(BaseModel):
    name: str
    ieee: Address
    capabilities: tuple[str, ...]

    @property
    def detects(self) -> str | None:
        if "presence" in self.capabilities:
            return "presence"
        if "occupancy" in self.capabilities:
            return "motion"
        return "daylight" if self.measures_light else None

    @property
    def measures_light(self) -> bool:
        return "illuminance" in self.capabilities


class FoundRoom(BaseModel):
    name: str
    id: UUID
    lights: tuple[UUID, ...]


class FoundLight(BaseModel):
    name: str
    id: UUID
    dimmable: bool = True
    temperature: bool = True


class FoundScene(BaseModel):
    name: str
    hue_scene_id: UUID
    room: UUID
    lights: tuple[UUID, ...]


class Inventory(BaseModel):
    """The output of circadia discover --hue."""

    rooms: list[FoundRoom]
    lights: list[FoundLight]
    devices: list[FoundSensor]
    scenes: list[FoundScene] = []


@dataclass(frozen=True)
class Proposal:
    """One difference, with the entries that would settle it. None removes one."""

    key: str
    message: str
    changes: Changes
    device: Mapping[str, str] | None = None

    @property
    def ignoring(self) -> Changes:
        """The entry that keeps this hardware out of future proposals."""
        if self.device is None:
            raise ValueError(f"{self.key} cannot be ignored. Your file already has it.")
        return {("ignored", self.key.replace(".", "_")): dict(self.device)}


@dataclass(frozen=True)
class Comparison:
    proposals: tuple[Proposal, ...]
    notes: tuple[str, ...]


def reconcile(
    home: Home,
    inventory: Inventory,
    *,
    assignments: Sequence[str] = (),
    taken_scenes: Collection[str] = (),
    choose: Choose | None = None,
) -> Comparison:
    """Propose changes to the equipment of the rooms. Their behavior stays as it is."""
    comparison = _Comparison(home, inventory, taken_scenes)
    return comparison.run(assignments, choose)


@dataclass
class _Target:
    """A room as it would look with every proposal accepted."""

    found: FoundRoom | None
    home: HomeRoom
    is_new: bool = False
    lamps: set[str] = field(default_factory=set)
    sensors: set[str] = field(default_factory=set)
    scenes: set[str] = field(default_factory=set)


class _Comparison:
    def __init__(self, home: Home, inventory: Inventory, taken_scenes: Collection[str]) -> None:
        self._home = home
        self._inventory = inventory
        self._taken_scenes = {*taken_scenes, "off", "manual", "skip"}
        self._lights = {light.id: light for light in inventory.lights}
        self._ignored = {str(device.hue or device.zigbee) for device in home.ignored.values()}
        self._targets: dict[str, _Target] = {}
        self._proposals: list[Proposal] = []
        self._notes: list[str] = []

    def run(self, assignments: Sequence[str], choose: Choose | None) -> Comparison:
        self._link_rooms()
        for name, target in self._targets.items():
            if target.is_new and target.found is not None:
                self._propose_room(name, target, target.found)
        sensors = self._group_sensors(assignments, choose)
        for name, target in self._targets.items():
            if target.found is not None and not target.is_new:
                self._compare_lamps(name, target, target.found)
            if target.found is not None:
                self._compare_scenes(name, target, target.found)
            self._add_sensors(name, target, sensors.get(name, []))
        self._find_missing()
        return Comparison(tuple(_combine(self._proposals, self._targets)), tuple(self._notes))

    def _propose(
        self, key: str, message: str, changes: Changes, device: Mapping[str, str] | None = None
    ) -> None:
        self._proposals.append(Proposal(key, message, changes, device))

    def _link_rooms(self) -> None:
        """Find the Hue room of every room, also after Hue has replaced it."""
        free = {
            room.id: room for room in self._inventory.rooms if str(room.id) not in self._ignored
        }
        unlinked = []
        for name, room in self._home.rooms.items():
            found = free.pop(room.hue_room, None) if room.hue_room else None
            self._targets[name] = _Target(
                found, room, False, set(room.lamps), set(room.sensors), set(room.hue_scenes)
            )
            if found is None:
                unlinked.append(name)
            elif found.name != room.name:
                message = f'Hue calls this room "{found.name}".'
                self._propose(f"{name}.name", message, {("rooms", name, "name"): found.name})
        for name in unlinked:
            target = self._targets[name]
            lamps = {lamp.hue for lamp in target.home.lamps.values()}
            match = next((room for room in free.values() if lamps.intersection(room.lights)), None)
            if match is not None:
                del free[match.id]
                target.found = match
                self._propose(
                    f"{name}.hue_room",
                    f'Its lamps are in the Hue room "{match.name}".',
                    {("rooms", name, "hue_room"): str(match.id)},
                )
            elif target.home.hue_room is not None:
                message = "Hue no longer has this room. Accepting removes all its settings."
                self._propose(name, message, {("rooms", name): None})
        for room in sorted(free.values(), key=lambda item: (item.name, item.id)):
            name = _unique(_slug(room.name, "room"), self._targets)
            self._targets[name] = _Target(room, HomeRoom(), is_new=True)

    def _propose_room(self, name: str, target: _Target, found: FoundRoom) -> None:
        changes: dict[tuple[str, ...], object] = {
            ("rooms", name, "name"): found.name,
            ("rooms", name, "hue_room"): str(found.id),
        }
        for light in self._by_name(found.lights):
            changes.update(self._lamp_changes(name, target, light))
        self._propose(
            name,
            f'New Hue room "{found.name}" with {len(target.lamps)} lamp(s).',
            changes,
            {"hue": str(found.id)},
        )

    def _compare_lamps(self, name: str, target: _Target, found: FoundRoom) -> None:
        known = {lamp.hue for lamp in target.home.lamps.values()}
        for light in self._by_name(found.lights):
            if light in known:
                continue
            changes = self._lamp_changes(name, target, light)
            if not changes:
                continue
            owner = self._owner(light)
            alias = next(place[3] for place, value in changes.items() if value is not None)
            label = self._lights[light].name
            message = f'New lamp "{label}".'
            if owner is not None:
                message = f'Hue has moved the lamp "{label}" here from {owner[0]}.'
            device = None if owner else {"hue": str(light)}
            self._propose(f"{name}.lamps.{alias}", message, changes, device)

    def _by_name(self, lights: Iterable[UUID]) -> list[UUID]:
        known = [self._lights[light] for light in lights if light in self._lights]
        return [light.id for light in sorted(known, key=lambda item: (item.name, item.id))]

    def _lamp_changes(
        self, name: str, target: _Target, light: UUID
    ) -> dict[tuple[str, ...], object]:
        found = self._lights.get(light)
        if found is None or str(light) in self._ignored:
            return {}
        if not found.dimmable:
            self._notes.append(f'{name}: "{found.name}" cannot be dimmed, so it stays out.')
            return {}
        changes: dict[tuple[str, ...], object] = {}
        owner = self._owner(light)
        if owner is not None:
            changes["rooms", owner[0], "lamps", owner[1]] = None
        label = target.found.name if target.found is not None else name
        alias = _unique(_local_slug(found.name, label, "lamp"), target.lamps)
        target.lamps.add(alias)
        entry = {"hue": str(light)}
        if not found.temperature:
            entry["tone"] = "fixed"
        changes["rooms", name, "lamps", alias] = entry
        return changes

    def _owner(self, light: UUID) -> tuple[str, str] | None:
        for name, room in self._home.rooms.items():
            for alias, lamp in room.lamps.items():
                if lamp.hue == light:
                    return name, alias
        return None

    def _compare_scenes(self, name: str, target: _Target, found: FoundRoom) -> None:
        known = set(target.home.hue_scenes.values())
        usable = {light for light in found.lights if self._is_usable(light)}
        for scene in sorted(
            self._inventory.scenes, key=lambda item: (item.name, item.hue_scene_id)
        ):
            identifier = scene.hue_scene_id
            if scene.room != found.id or identifier in known or str(identifier) in self._ignored:
                continue
            if not scene.lights or not usable.issuperset(scene.lights):
                self._notes.append(
                    f'{name}: The Hue scene "{scene.name}" also controls other devices, so it '
                    "stays out."
                )
                continue
            alias = _unique(_slug(scene.name, "scene"), target.scenes | self._taken_scenes)
            target.scenes.add(alias)
            self._propose(
                f"{name}.hue_scenes.{alias}",
                f'New Hue scene "{scene.name}".',
                {("rooms", name, "hue_scenes", alias): str(identifier)},
                {"hue": str(identifier)},
            )

    def _is_usable(self, light: UUID) -> bool:
        found = self._lights.get(light)
        return found is not None and found.dimmable and str(light) not in self._ignored

    def _group_sensors(
        self, assignments: Sequence[str], choose: Choose | None
    ) -> dict[str, list[FoundSensor]]:
        wanted: dict[str, str] = {}
        for item in assignments:
            address, _, room = item.partition("=")
            if room not in self._targets or address in wanted:
                names = ", ".join(self._targets)
                raise ValueError(f"Expected unique IEEE=ROOM. Available rooms: {names}")
            wanted[address] = room
        known: set[str] = set()
        for home in self._home.rooms.values():
            known.update(sensor.zigbee for sensor in home.sensors.values())
        grouped: dict[str, list[FoundSensor]] = {}
        for sensor in sorted(self._inventory.devices, key=lambda item: (item.name, item.ieee)):
            if sensor.detects is None or sensor.ieee in known or sensor.ieee in self._ignored:
                continue
            room = wanted.pop(sensor.ieee, None) or self._match(sensor)
            label = f'"{sensor.name}" ({sensor.ieee}, {sensor.detects})'
            if choose is not None:
                room = choose(label, tuple(self._targets), room)
            if room is None:
                self._notes.append(
                    f"The sensor {label} has no room. Add --assign {sensor.ieee}=ROOM."
                )
                continue
            grouped.setdefault(room, []).append(sensor)
        if wanted:
            raise ValueError(f"Not a new sensor: {', '.join(wanted)}")
        return grouped

    def _match(self, sensor: FoundSensor) -> str | None:
        """Guess the room from names such as flur/tuer or Flur Tür."""
        head, separator, _ = sensor.name.partition("/")
        key = _slug(head, "")
        matches = []
        for name, target in self._targets.items():
            label = _slug(target.found.name if target.found else target.home.name or name, "")
            if label and (key == label or (not separator and key.startswith(label + "_"))):
                matches.append(name)
        return matches[0] if len(matches) == 1 else None

    def _add_sensors(self, name: str, target: _Target, sensors: list[FoundSensor]) -> None:
        home = target.home
        sources = [key for key, sensor in home.sensors.items() if sensor.detects == "daylight"]
        label = target.found.name if target.found is not None else home.name or name
        added: dict[str, FoundSensor] = {}
        for sensor in sensors:
            local = sensor.name.partition("/")[2] or sensor.name
            alias = _unique(_local_slug(local, label, "sensor"), target.sensors)
            target.sensors.add(alias)
            added[alias] = sensor
            changes: dict[tuple[str, ...], object] = {
                ("rooms", name, "sensors", alias): {
                    "zigbee": sensor.ieee,
                    "detects": sensor.detects,
                }
            }
            if sensor.detects == "daylight":
                sources.append(alias)
                if len(sources) == 2 and home.daylight_from is None:
                    changes["rooms", name, "daylight_from"] = sources[0]
                    self._notes.append(
                        f"{name}: Several sensors detect daylight. "
                        f"daylight_from picks {sources[0]}."
                    )
            self._propose(
                f"{name}.sensors.{alias}",
                f'New sensor "{sensor.name}", which detects {sensor.detects}.',
                changes,
                {"zigbee": sensor.ieee},
            )
        if not target.is_new:
            return
        measuring = [alias for alias, sensor in added.items() if sensor.measures_light]
        if measuring:
            self._propose(name, "", {("rooms", name, "dark_below_lux"): _DARK_BELOW_LUX})
        elif added:
            self._propose(name, "", {("rooms", name, "turn_on_when"): "always"})
            self._notes.append(
                f"{name}: No sensor measures light, so the lamps also turn on by day."
            )
        if len(measuring) > 1 and not sources:
            self._propose(name, "", {("rooms", name, "daylight_from"): measuring[0]})
            self._notes.append(
                f"{name}: Several sensors measure light. daylight_from picks {measuring[0]}."
            )

    def _find_missing(self) -> None:
        sensors = {device.ieee for device in self._inventory.devices}
        scenes = {scene.hue_scene_id for scene in self._inventory.scenes}
        for name, room in self._home.rooms.items():
            for alias, lamp in room.lamps.items():
                if lamp.hue not in self._lights:
                    self._remove("Hue no longer has this lamp.", name, "lamps", alias)
            for alias, scene in room.hue_scenes.items():
                if scene not in scenes:
                    self._remove("Hue no longer has this scene.", name, "hue_scenes", alias)
            for alias, sensor in room.sensors.items():
                if sensor.zigbee not in sensors:
                    self._remove("Zigbee2MQTT no longer has this sensor.", name, "sensors", alias)

    def _remove(self, message: str, *place: str) -> None:
        self._propose(".".join(place), message, {("rooms", *place): None})


def _combine(proposals: Iterable[Proposal], targets: Mapping[str, _Target]) -> Iterable[Proposal]:
    """Present a new room as one proposal with everything in it."""
    rooms: dict[str, Proposal] = {}
    others = []
    for proposal in proposals:
        name = proposal.key.partition(".")[0]
        if not targets[name].is_new:
            others.append(proposal)
        elif name not in rooms:
            rooms[name] = proposal
        else:
            first = rooms[name]
            changes = {**first.changes, **proposal.changes}
            rooms[name] = Proposal(first.key, first.message, changes, first.device)
    return [*rooms.values(), *others]


def _slug(value: str, fallback: str) -> str:
    folded = value.casefold().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    text = unicodedata.normalize("NFKD", folded).encode("ascii", "ignore").decode()
    key = re.sub("[^a-z0-9]+", "_", text).strip("_")
    if not key:
        return fallback
    return key if key[0].isalpha() else f"{fallback}_{key}"


def _local_slug(value: str, room: str, fallback: str) -> str:
    """Leave the name of the room out of the names inside it."""
    key = _slug(value, fallback)
    short = key.removeprefix(_slug(room, "") + "_")
    return short if short[:1].isalpha() else key


def _unique(key: str, taken: Iterable[str]) -> str:
    candidate = key
    suffix = 1
    while candidate in taken:
        suffix += 1
        candidate = f"{key}_{suffix}"
    return candidate
