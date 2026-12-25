from backend.features.home.domain import (
    Door,
    HomeChange,
    Lamp,
    Point,
    Room,
    Sensor,
    ViewAngle,
)
from circadia.config import Config

from .floorplan import (
    Direction,
    DoorPlan,
    FloorPlan,
    LampPlace,
    Position,
    RoomPlan,
    SensorPlace,
    Size,
)


def planned(plan: FloorPlan, change: HomeChange, config: Config) -> FloorPlan:
    rooms = dict(plan.rooms)
    for name, room in change.rooms.items():
        if room is None:
            rooms.pop(name, None)
        else:
            rooms[name] = _room_plan(room, config)
    doors = plan.doors if change.doors is None else dict(map(_door_plan, change.doors))
    return FloorPlan(rooms=rooms, doors=doors)


def _room_plan(room: Room, config: Config) -> RoomPlan:
    settings = config.home.rooms.get(room.id)
    lamps = (
        {} if settings is None else {str(e.hue): a for a, e in settings.lamps.items()}
    )
    sensors = (
        {} if settings is None else {e.zigbee: a for a, e in settings.sensors.items()}
    )
    lamp_places = {
        lamps[lamp.id]: _lamp_place(lamp) for lamp in room.lamps if lamp.id in lamps
    }
    sensor_places = {sensors[each.id]: _sensor_place(each) for each in room.sensors}
    return RoomPlan(
        name=room.name if settings is None else None,
        type=room.type,
        at=_point(room),
        size=Size(_metres(room.width), _metres(room.depth)),
        shape=None if room.shape is None else tuple(map(_point, room.shape)),
        view=ViewAngle(
            _metres(room.view_angle.azimuth), _metres(room.view_angle.elevation)
        ),
        wants_door=room.wants_door,
        lamps=lamp_places,
        sensors=sensor_places,
    )


def _lamp_place(lamp: Lamp) -> LampPlace:
    return LampPlace(kind=lamp.kind, at=_point(lamp))


def _sensor_place(sensor: Sensor) -> SensorPlace:
    return SensorPlace(
        at=Position(_metres(sensor.x), _metres(sensor.y), _metres(sensor.z)),
        facing=Direction(_metres(sensor.nx), _metres(sensor.nz)),
        at_door=sensor.at_door,
    )


def _door_plan(door: Door) -> tuple[str, DoorPlan]:
    return door.id, DoorPlan(
        at=_point(door), horizontal=door.horizontal, width=_metres(door.width)
    )


def _point(place: Point | Room | Lamp | Door) -> Point:
    return Point(_metres(place.x), _metres(place.z))


def _metres(value: float) -> float:
    return round(value, 3)
