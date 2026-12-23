from backend.features.home.domain import (
    Door,
    Home,
    HomeRepository,
    Lamp,
    LampKind,
    Light,
    Phase,
    Point,
    Room,
    RoomLight,
    RoomType,
    Sensor,
    SunEvent,
    ViewAngle,
)

HALLWAY = Room(
    id="flur",
    name="Flur",
    type=RoomType.FLUR,
    x=0,
    z=3.6,
    width=5.3,
    depth=1.4,
    shape=(Point(0, 3.6), Point(5.3, 3.6), Point(5.3, 5), Point(0, 5)),
    view_angle=ViewAngle(azimuth=1.12, elevation=0.78),
    hold_seconds=90,
    lamps=(Lamp(id="f1", name="Hinten", kind=LampKind.CEILING, x=1.32, z=4.3),),
    sensors=(
        Sensor(
            id="s2",
            name="Türsensor",
            battery=12,
            x=5.1,
            y=1.45,
            z=3.72,
            nx=0,
            nz=1,
            at_door=True,
        ),
    ),
    applied={
        "abend": RoomLight(brightness=34, warmth=72, lamps={"f1": Light(brightness=20, warmth=80)})
    },
    wants_door=False,
)

SAMPLE_HOME = Home(
    phases=(Phase(id="abend", name="Abend", start=1110, fade=75, sun=SunEvent.SET),),
    rooms=(HALLWAY,),
    occupied_room_id="flur",
    doors=(Door(id="haustuer", x=5.3, z=4.3, horizontal=False, width=0.9),),
    spare=(
        Lamp(id="n1", name="Stehlampe", kind=LampKind.FLOOR, x=0, z=0),
        Sensor(id="n2", name="Neuer Sensor", battery=100, x=0, y=0, z=0, nx=0, nz=0),
    ),
)


class FakeHomeRepository(HomeRepository):
    def __init__(self) -> None:
        self._home: Home | None = None

    async def get(self) -> Home | None:
        return self._home

    async def save(self, home: Home) -> None:
        self._home = home
