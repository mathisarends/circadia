from backend.features.home.application import HomeClock, HomeStore
from backend.features.home.domain import (
    Door,
    Home,
    HomeChange,
    Lamp,
    LampId,
    LampKind,
    Light,
    Phase,
    Room,
    RoomId,
    RoomLight,
    RoomType,
    Sensor,
    SensorId,
    ViewAngle,
)

_HALLWAY_ID = RoomId("flur")

HALLWAY = Room(
    id=_HALLWAY_ID,
    name="Flur",
    type=RoomType.FLUR,
    x=0,
    z=3.6,
    width=5.3,
    depth=1.4,
    shape=None,
    view_angle=ViewAngle(azimuth=1.12, elevation=0.78),
    hold_seconds=90,
    lamps=(
        Lamp(
            id=LampId("f1"),
            name="Hinten",
            room_id=_HALLWAY_ID,
            kind=LampKind.CEILING,
            x=1.32,
            z=4.3,
        ),
        Lamp(
            id=LampId("f2"),
            name="Vorn",
            room_id=_HALLWAY_ID,
            kind=LampKind.CEILING,
            x=3.98,
            z=4.3,
        ),
    ),
    sensors=(
        Sensor(
            id=SensorId("s2"),
            name="Türsensor",
            room_id=_HALLWAY_ID,
            x=5.1,
            y=1.45,
            z=3.72,
            nx=0,
            nz=1,
            at_door=True,
        ),
    ),
    applied={
        "tag": RoomLight(brightness=80, warmth=20),
        "abend": RoomLight(
            brightness=34, warmth=72, lamps={"f1": Light(brightness=20, warmth=80)}
        ),
    },
    wants_door=False,
)

SAMPLE_HOME = Home(
    phases=(
        Phase(id="tag", name="Tag", start=540, fade=60),
        Phase(id="abend", name="Abend", start=1110, fade=75),
    ),
    rooms=(HALLWAY,),
    doors=(Door(id="haustuer", x=5.3, z=4.3, horizontal=False, width=0.9),),
    spare=(
        Lamp(
            id=LampId("n1"),
            name="Stehlampe",
            room_id=_HALLWAY_ID,
            kind=LampKind.FLOOR,
            x=0,
            z=0,
        ),
        Sensor(
            id=SensorId("n2"),
            name="Neuer Sensor",
            room_id=None,
            x=0,
            y=0,
            z=0,
            nx=0,
            nz=0,
        ),
    ),
)


class FakeHomeStore(HomeStore):
    def __init__(self) -> None:
        self.home = SAMPLE_HOME

    async def load(self) -> Home:
        return self.home

    async def reload(self) -> Home | None:
        return self.home

    async def change(self, change: HomeChange) -> Home:
        self.home = self.home.with_change(change)
        return self.home


class FakeClock(HomeClock):
    def __init__(self) -> None:
        self.now_seconds = 0.0
        self.now_minute = 720.0

    def minute(self) -> float:
        return self.now_minute

    def elapsed_seconds(self) -> float:
        return self.now_seconds
