from typing import assert_never

from pydantic import TypeAdapter

from backend.features.home.domain import (
    Home,
    HomeChange,
    HomeEvent,
    HomeSnapshot,
    LampState,
    SensorState,
)

from .schemas import (
    HomeChangedEvent,
    HomeChangeSchema,
    HomeEventSchema,
    HomeSchema,
    LampChangedEvent,
    LampStateSchema,
    SensorChangedEvent,
    SensorStateSchema,
    SnapshotEvent,
)

_HOME_CHANGE_ADAPTER = TypeAdapter(HomeChange)


def to_home_change(body: HomeChangeSchema) -> HomeChange:
    return _HOME_CHANGE_ADAPTER.validate_python(body.model_dump())


def to_event_schema(event: HomeEvent) -> HomeEventSchema:
    match event:
        case HomeSnapshot():
            return _to_snapshot(event)
        case Home():
            return HomeChangedEvent(home=to_home_schema(event))
        case LampState():
            return LampChangedEvent(lamp=LampStateSchema.model_validate(event))
        case SensorState():
            return SensorChangedEvent(sensor=SensorStateSchema.model_validate(event))
        case _:
            assert_never(event)


def to_home_schema(home: Home) -> HomeSchema:
    return HomeSchema.model_validate(home)


def _to_snapshot(event: HomeSnapshot) -> SnapshotEvent:
    lamps = [LampStateSchema.model_validate(lamp) for lamp in event.lamps.values()]
    sensors = [
        SensorStateSchema.model_validate(sensor) for sensor in event.sensors.values()
    ]
    return SnapshotEvent(
        minute=event.minute,
        home=to_home_schema(event.home),
        lamps=lamps,
        sensors=sensors,
    )
