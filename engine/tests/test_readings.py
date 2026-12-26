from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from homes import example

from circadia import heating
from circadia.adapters.offline import (
    NoPublisher,
    RecordingLights,
    SilentJournal,
    VirtualClock,
)
from circadia.adapters.timeline import (
    Capture,
    Climate,
    EventFilter,
    EventStore,
    Heating,
    Kind,
    Lighting,
    Thermostat,
    Timeline,
    Writer,
)
from circadia.application import Engine
from circadia.domain import (
    AirReportEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)

_ROOM = "wohnzimmer"
_START = datetime(2026, 12, 12, 19, tzinfo=UTC)


async def test_live_climate_and_scenes_change_independently_of_ticks(
    tmp_path: Path,
) -> None:
    config = example("climate")
    db = tmp_path / "home.db"
    log = SilentJournal()
    clock = VirtualClock(_START, ZoneInfo(config.timezone))
    writer = Writer(EventStore(db), clock, log)
    capture = Capture(config, writer, 60, simulated=True)
    engine = Engine(config.policies(), clock, RecordingLights(), NoPublisher(), log)
    engine.observe_state = capture.state
    engine.observe_input = capture.observe
    air = "0x0000000000000002"
    pir = "0x0000000000000001"
    async with writer.running():
        await engine.handle(_ROOM, ZigbeeBridgeAvailabilityEvent(online=True))
        await engine.handle(_ROOM, SensorAvailabilityEvent(air, online=True))
        await engine.handle(_ROOM, SensorAvailabilityEvent(pir, online=True))
        await engine.handle(_ROOM, AirReportEvent(air, temperature=19, humidity=58))
        await engine.handle(_ROOM, SensorReportEvent(pir, active=True, lux=5))
        await engine.handle(_ROOM, AirReportEvent(air, humidity=59))
        await engine.handle(_ROOM, TickEvent())
    timeline = Timeline(db)
    readings = timeline.events(EventFilter(kind=Kind.CLIMATE)).events
    assert readings[-1].event.payload == Climate(temperature=19, humidity=59)
    scenes = timeline.events(EventFilter(kind=Kind.LIGHTING)).events
    assert [
        entry.event.payload.scene
        for entry in scenes
        if isinstance(entry.event.payload, Lighting)
    ] == [None, "warm"]
    assert not timeline.events(EventFilter(kind=Kind.LIGHT)).events


async def test_valve_readings_are_distinct_from_the_target(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    clock = VirtualClock(_START, ZoneInfo("UTC"))
    writer = Writer(EventStore(db), clock, SilentJournal())
    capture = Capture(example("climate"), writer, 60, simulated=False)
    report = heating.ThermostatReportEvent(
        "0x0000000000000003", temperature=18, local_temperature=19.5
    )
    target = heating.Target(21, heating.Reason.SCHEDULE)
    async with writer.running():
        capture.heat(_ROOM, report, target)
        capture.heat(_ROOM, heating.TickEvent(), target)
    timeline = Timeline(db)
    (change,) = timeline.events(EventFilter(kind=Kind.HEATING)).events
    assert change.event.payload == Heating(temperature=21, reason="schedule")
    (sensor,) = timeline.events(EventFilter(kind=Kind.THERMOSTAT)).events
    assert sensor.event.payload == Thermostat(
        measured=19.5, setpoint=18, switched_off=None
    )
    assert sensor.event.device == "wohnzimmer/heizung"
