import asyncio
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from z2mify.testing import FakeZ2M, binary, numeric

from circadia import heating, thermostats
from circadia.adapters import fritz
from circadia.adapters.offline import SilentJournal, VirtualClock
from circadia.adapters.radiators import Radiators
from circadia.adapters.zigbee import ZigbeeLink
from circadia.config import parse
from circadia.domain import Event, SensorReportEvent

ADDRESS = "0x0000000000000001"
SENSOR = "0x0000000000000002"
HOME = """
timezone: UTC
rooms:
  bad:
    heating: {schedule: {"06:30": 22, "23:00": 17}, away: 16}
    thermostats: {left: {zigbee: bad/valve}}
    lamps: {lamp: {hue: Lamp}}
    sensors: {door: {zigbee: bad/door, detects: motion}}
    schedule: {"00:00": bright}
scenes:
  bright: {brightness: 80, warmth: 20}
ids:
  hue_lamps: {Lamp: "00000000-0000-0000-0000-000000000001"}
  zigbee:
    bad/valve: "0x0000000000000001"
    bad/door: "0x0000000000000002"
"""
CLIMATE = {
    "type": "climate",
    "features": [
        numeric(
            "occupied_heating_setpoint", unit="°C", access=7, value_min=4, value_max=35
        ),
        {
            "type": "enum",
            "name": "system_mode",
            "property": "system_mode",
            "access": 7,
            "values": ["off", "auto", "heat"],
        },
    ],
}


@pytest.mark.parametrize(
    ("control", "mode", "temperature", "writes_expected"),
    [(True, "heat", 22, 1), (True, "off", 18, 0), (False, "heat", 22, 0)],
)
async def test_one_link_for_motion_and_only_explicitly_controlled_radiators(
    *, control: bool, mode: str, temperature: float, writes_expected: int
) -> None:
    fake = FakeZ2M(cache_state=False)
    fake.add_device("bad/valve", ieee=ADDRESS, exposes=[CLIMATE])
    fake.add_device("bad/door", ieee=SENSOR, exposes=[binary("occupancy")])
    fake.add_device("bad/other", exposes=[CLIMATE])
    config = parse(HOME)
    journal = SilentJournal()
    inbox = thermostats.Inbox()
    radiators = Radiators(config, inbox, journal, control=control)
    clock = VirtualClock(
        datetime(2026, 12, 12, 12, tzinfo=ZoneInfo("UTC")), ZoneInfo("UTC")
    )
    engine = thermostats.HeatingEngine(config.heating, clock, radiators, journal)
    motion = asyncio.Event()
    ready = asyncio.Event()

    def received(room: str, event: Event) -> None:
        if room == "bad" and isinstance(event, SensorReportEvent) and event.active:
            motion.set()

    link = ZigbeeLink(config, received, journal, radiators=radiators)
    async with asyncio.timeout(6), asyncio.TaskGroup() as tasks:
        connection = tasks.create_task(link.run(fake, ready.set))
        worker = tasks.create_task(inbox.run(engine))
        await ready.wait()
        await fake.report("bad/door", {"occupancy": True})
        await motion.wait()
        await fake.report(
            "bad/valve", {"system_mode": mode, "occupied_heating_setpoint": 18}
        )
        await fake.settle()
        ready.clear()
        await ready.wait()
        assert engine.targets["bad"].temperature == 22
        valve = engine.states["bad"].thermostat(ADDRESS)
        assert valve.temperature == temperature
        assert valve.switched_off == (mode == "off")
        connection.cancel()
        worker.cancel()
    writes = [item for item in fake.commands if item[1] == "set"]
    expected = [("bad/valve", "set", {"occupied_heating_setpoint": 22})]
    assert writes == expected * writes_expected
    assert bool(fake.commands) == control


@pytest.mark.parametrize(
    ("control", "expected"), [(True, "remote_temperature"), (False, None)]
)
async def test_temperature_source_returns_to_local_when_stale(
    expected: str | None, *, control: bool
) -> None:
    text = await asyncio.to_thread(
        Path("config/climate.yml").read_text, encoding="utf-8"
    )
    config = parse(
        text.replace("use_room_temperature: false", "use_room_temperature: true")
    )
    clock = VirtualClock(
        datetime(2026, 1, 1, 12, tzinfo=ZoneInfo("UTC")), ZoneInfo("UTC")
    )
    fake = FakeZ2M(cache_state=False)
    valve = "0x0000000000000003"
    selector = "temperature_sensor_select"
    external = "external_temperature_input"
    fake.add_device(
        "air",
        ieee=SENSOR,
        exposes=[numeric("temperature", unit="°C"), numeric("humidity", unit="%")],
    )
    fake.add_device(
        "valve",
        ieee=valve,
        exposes=[
            CLIMATE,
            numeric(external, unit="°C", access=7),
            {
                "type": "enum",
                "name": selector,
                "property": selector,
                "access": 7,
                "values": ["remote_temperature", "local_temperature"],
            },
        ],
    )
    radiators = Radiators(config, thermostats.Inbox(), SilentJournal(), control=control)
    client = fake.client(clock=clock.local)
    radiators.attach(client)
    async with asyncio.timeout(5), client:
        await fake.report("air", {"temperature": 20.4})
        await radiators.sync_temperatures(clock)
        await fake.settle()
        assert fake.state("valve").get(external) == (20.4 if control else None)
        assert fake.state("valve").get(selector) == expected
        clock.seconds = 4501
        await fake.report("air", {"humidity": 68})
        await radiators.sync_temperatures(clock)
        await fake.settle()
        assert fake.state("valve").get(selector) == (
            "local_temperature" if control else None
        )
        assert bool(fake.commands) == control


async def test_local_temperature_detects_airing_without_a_contact() -> None:
    config = parse(
        HOME.replace(
            "heating: {schedule:", "heating: {window_detection: true, schedule:"
        )
    )
    clock = VirtualClock(
        datetime(2026, 1, 1, 12, tzinfo=ZoneInfo("UTC")), ZoneInfo("UTC")
    )
    fake = FakeZ2M(cache_state=False)
    valve = {
        **CLIMATE,
        "features": [
            *CLIMATE["features"],
            numeric("local_temperature", unit="°C", access=5),
        ],
    }
    fake.add_device("valve", ieee=ADDRESS, exposes=[valve])
    inbox = thermostats.Inbox()
    journal = SilentJournal()
    radiators = Radiators(config, inbox, journal, control=True)
    notices: asyncio.Queue[bool] = asyncio.Queue()
    engine = thermostats.HeatingEngine(
        config.heating,
        clock,
        radiators,
        journal,
        airing=lambda _room, active: notices.put_nowait(active),
    )
    client = fake.client(clock=clock.local)
    radiators.attach(client)
    async with asyncio.timeout(5), client, asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(inbox.run(engine))
        await fake.report(
            "valve",
            {
                "local_temperature": 23,
                "system_mode": "heat",
                "occupied_heating_setpoint": 22,
            },
        )
        clock.seconds = 120
        await fake.report("valve", {"local_temperature": 20})
        assert await notices.get()
        await fake.settle()
        assert fake.state("valve")["occupied_heating_setpoint"] == 12
        clock.seconds = 240
        await fake.report("valve", {"local_temperature": 22})
        assert not await notices.get()
        await fake.settle()
        assert fake.state("valve")["occupied_heating_setpoint"] == 22
        worker.cancel()


async def test_reload_drops_previous_device_permission() -> None:
    config = parse(HOME)
    radiators = Radiators(config, thermostats.Inbox(), SilentJournal(), control=True)
    fake = FakeZ2M()
    fake.add_device("bad/valve", ieee=ADDRESS, exposes=[CLIMATE])
    client = fake.client()
    radiators.attach(client)
    async with asyncio.timeout(5), client:
        radiators.rebind(
            parse(HOME.replace("0x0000000000000001", "0x0000000000000003"))
        )
        await radiators.apply("bad", heating.SetTemperature(25, frozenset({ADDRESS})))
    assert not fake.commands


@pytest.mark.parametrize(
    ("readings", "expected"),
    [([False, False], False), ([False, None], None), ([None, True], True)],
)
async def test_presence_requires_every_phone_to_be_known_before_departure(
    readings: list[bool | None], expected: bool | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Router:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def get_hosts_info(self) -> list[dict[str, object]]:
            return [
                {"name": str(i), "mac": str(i), "status": value}
                for i, value in enumerate(readings)
            ]

    class Mailbox(thermostats.Inbox):
        def put(self, room: str | None, event: heating.Event) -> None:
            observed.put_nowait(event)

    monkeypatch.setattr(fritz, "FritzHosts", Router)
    monkeypatch.setenv("FRITZ_USERNAME", "fake")
    monkeypatch.setenv("FRITZ_PASSWORD", "fake")
    observed: asyncio.Queue[heating.Event] = asyncio.Queue()
    watch = fritz.PhoneWatch(("0", "1"), Mailbox(), SilentJournal())
    async with asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(watch.run())
        event = await asyncio.wait_for(observed.get(), 4)
        worker.cancel()
    assert event == heating.PresenceEvent(expected)
