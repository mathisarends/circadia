import asyncio
import json
import sys
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import override
from zoneinfo import ZoneInfo

import httpx2
import pytest
from homes import example
from sonosify import DiscoveryError

from circadia.adapters import sonos
from circadia.adapters.offline import SilentJournal, VirtualClock
from circadia.adapters.timeline import (
    Capture,
    Ending,
    EventFilter,
    EventStore,
    Kind,
    Media,
    MediaSource,
    Metric,
    PeriodFilter,
    PlayState,
    Timeline,
    Writer,
)
from circadia.cli import main
from circadia.config import Config, ConfigError
from circadia.domain import Departure

_GROUPS = """
<ZoneGroups>
  <ZoneGroup ID="pair" Coordinator="A">
    <ZoneGroupMember UUID="A" ZoneName="Kitchen" Location="http://192.0.2.1:1400"/>
    <ZoneGroupMember UUID="B" ZoneName="Living Room" Location="http://192.0.2.2:1400"/>
  </ZoneGroup>
  <ZoneGroup ID="solo" Coordinator="C">
    <ZoneGroupMember UUID="C" ZoneName="Study" Location="http://192.0.2.3:1400"/>
  </ZoneGroup>
</ZoneGroups>
"""


class Players:
    def __init__(self) -> None:
        self.state = "PLAYING"
        self.uri = "x-sonos-spotify:track:example"
        self.metadata = (
            "<DIDL-Lite><item><title>Late Platform</title>"
            "<creator>The Glass Map</creator><album>Minute Hand</album></item></DIDL-Lite>"
        )
        self.volume = {"192.0.2.1": 0, "192.0.2.2": 14, "192.0.2.3": 36}
        self.groups = _GROUPS
        self.unreachable = ""
        self.before_position: Callable[[], None] | None = None
        self.actions: list[tuple[str, str]] = []

    async def post(
        self, url: str, *, content: str, headers: dict[str, str]
    ) -> httpx2.Response:
        address = httpx2.URL(url).host
        if address == self.unreachable:
            raise httpx2.ConnectError("unavailable")
        action = headers["SOAPACTION"].strip('"').split("#")[-1]
        assert action in content
        self.actions.append((address, action))
        match action:
            case "GetZoneGroupState":
                body = f"<ZoneGroupState>{escape(self.groups)}</ZoneGroupState>"
            case "GetTransportInfo":
                body = f"<CurrentTransportState>{self.state}</CurrentTransportState>"
            case "GetPositionInfo":
                if self.before_position:
                    self.before_position()
                body = (
                    f"<TrackURI>{escape(self.uri)}</TrackURI><Track>2</Track>"
                    f"<TrackMetaData>{escape(self.metadata)}</TrackMetaData>"
                )
            case "GetVolume":
                body = f"<CurrentVolume>{self.volume[address]}</CurrentVolume>"
            case "Pause":
                body = ""
            case _:
                raise AssertionError(action)
        return httpx2.Response(
            200, text=f"<Envelope><Body><Response>{body}</Response></Body></Envelope>"
        )


@pytest.fixture
def players(monkeypatch: pytest.MonkeyPatch) -> Players:
    speakers = Players()
    monkeypatch.setattr(httpx2.AsyncClient, "post", speakers.post)
    return speakers


class Visit:
    def __init__(self, config: Config, *, control: bool = True) -> None:
        self.events: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self.clock = VirtualClock(datetime(2026, 1, 1, tzinfo=UTC), ZoneInfo("UTC"))
        self.playback = sonos.Playback(config, self.clock, self, control=control)

    def record(self, kind: str, room: str, **_fields: object) -> None:
        self.events.put_nowait((kind, room))

    async def leave(self, count: int = 1) -> list[tuple[str, str]]:
        async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
            worker = tasks.create_task(self.playback.run())
            self.playback.observe(home=True)
            self.playback.observe(home=False)
            self.clock.seconds += 120
            self.playback.observe(home=False)
            events = [await self.events.get() for _ in range(count)]
            worker.cancel()
        return sorted(events)


def home(*rooms: str) -> Config:
    return example(
        "circadia",
        {
            "presence": {"devices": ["phone"]},
            "sonos": {"pause_on_leave": list(rooms), "speaker_ip": "192.0.2.2"},
        },
    )


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ({"presence": {}}, "presence.devices"),
        ({"sonos/pause_on_leave": []}, "at least 1 item"),
        ({"sonos/pause_on_leave": ["Room", "ROOM"]}, "only once"),
        ({"sonos/after": "0s"}, "longer than 0s"),
        ({"sonos/speaker_ip": "not-an-address"}, "IPv4"),
        ({"sonos": {}}, "sonos.rooms or sonos.pause_on_leave"),
        ({"sonos/rooms": {"kitchen": "Music", "study": "MUSIC"}}, "only once"),
        ({"sonos/rooms": {"garden": "Outside"}}, "configured Circadia room"),
    ],
)
def test_invalid_sonos_configuration(entries: dict[str, object], message: str) -> None:
    initial = {
        "presence": {"devices": ["phone"]},
        "sonos": {"pause_on_leave": ["Room"]},
    }
    with pytest.raises(ConfigError, match=message):
        example("circadia", {**initial, **entries})


def test_departure_needs_home_then_confirmed_absence_once_per_visit() -> None:
    departure = Departure(60)
    assert not departure.confirmed(0, home=False)
    assert not departure.confirmed(120, home=False)
    assert not departure.confirmed(130, home=True)
    assert not departure.confirmed(160, home=False)
    assert not departure.confirmed(190, home=None)
    assert not departure.confirmed(220, home=False)
    assert not departure.confirmed(250, home=True)
    assert not departure.confirmed(280, home=False)
    assert not departure.confirmed(310, home=False)
    assert departure.confirmed(340, home=False)
    assert not departure.confirmed(700, home=False)
    assert not departure.confirmed(710, home=True)
    assert not departure.confirmed(720, home=False)
    assert departure.confirmed(780, home=False)


def test_sonos_inventory_needs_only_one_ip(
    players: Players,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = ["circadia", "sonos", "--speaker-ip", "192.0.2.2", "--json"]
    monkeypatch.setattr(sys, "argv", args)
    main()
    assert json.loads(capsys.readouterr().out)["speakers"] == [
        {"room": "Kitchen", "coordinator": "Kitchen"},
        {"room": "Living Room", "coordinator": "Kitchen"},
        {"room": "Study", "coordinator": "Study"},
    ]
    assert players.actions == [("192.0.2.2", "GetZoneGroupState")]


async def test_failed_multicast_suggests_a_direct_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unreachable(*, timeout_seconds: float) -> None:
        raise DiscoveryError(f"unreachable after {timeout_seconds}s")

    monkeypatch.setattr(sonos, "discover", unreachable)
    with pytest.raises(ValueError, match="--speaker-ip"):
        await sonos.list_speakers(None)


@pytest.mark.parametrize(
    "rooms",
    [
        pytest.param(("Living Room",), id="member"),
        pytest.param(("Kitchen", "living room"), id="both-members"),
    ],
)
async def test_pauses_the_coordinator_once_and_leaves_other_groups_alone(
    players: Players, rooms: tuple[str, ...]
) -> None:
    visit = Visit(home(*rooms))
    assert await visit.leave() == [("sonos_paused", "Kitchen")]
    assert players.actions == [
        ("192.0.2.2", "GetZoneGroupState"),
        ("192.0.2.1", "GetTransportInfo"),
        ("192.0.2.1", "GetPositionInfo"),
        ("192.0.2.1", "Pause"),
    ]


@pytest.mark.parametrize(
    ("state", "uri"),
    [
        ("STOPPED", "x-sonos-spotify:track"),
        ("PAUSED_PLAYBACK", "x-sonos-spotify:track"),
        ("PLAYING", "x-sonos-htastream:TV:spdif"),
        ("PLAYING", "x-rincon-stream:line"),
        ("PLAYING", ""),
    ],
)
async def test_ignores_inactive_groups_and_external_inputs(
    players: Players, state: str, uri: str
) -> None:
    players.state = state
    players.uri = uri
    visit = Visit(home("Study"))
    assert await visit.leave() == [("sonos_skipped", "Study")]
    assert ("192.0.2.3", "Pause") not in players.actions


async def test_simulation_reads_playback_without_writing(players: Players) -> None:
    visit = Visit(home("Kitchen"), control=False)
    assert await visit.leave() == [("sonos_would_pause", "Kitchen")]
    assert players.actions[-1] == ("192.0.2.1", "GetPositionInfo")


async def test_missing_and_unreachable_groups_cannot_block_a_working_one(
    players: Players,
) -> None:
    players.unreachable = "192.0.2.3"
    visit = Visit(home("Kitchen", "Study", "Living", "Bathroom"))
    assert await visit.leave(4) == [
        ("sonos_paused", "Kitchen"),
        ("sonos_unavailable", "Bathroom"),
        ("sonos_unavailable", "Living"),
        ("sonos_unavailable", "Study"),
    ]
    assert players.actions.count(("192.0.2.1", "Pause")) == 1


async def test_unavailable_discovery_is_logged(players: Players) -> None:
    players.groups = "invalid"
    visit = Visit(home("Study"))
    assert await visit.leave() == [("sonos_unavailable", "")]


async def test_speakers_can_be_enabled_on_reload(players: Players) -> None:
    visit = Visit(example("circadia"))
    visit.playback.observe(home=True)
    visit.playback.observe(home=False)
    visit.playback.rebind(home("Study"))
    assert await visit.leave() == [("sonos_paused", "Study")]
    assert players.actions.count(("192.0.2.3", "Pause")) == 1


async def test_removing_permission_during_a_read_prevents_the_write(
    players: Players,
) -> None:
    visit = Visit(home("Study"))
    disabled = example("circadia")
    players.before_position = lambda: visit.playback.rebind(disabled)
    assert await visit.leave() == [("sonos_skipped", "Study")]
    assert players.actions[-1] == ("192.0.2.3", "GetPositionInfo")


async def test_return_during_a_read_cancels_the_pause(players: Players) -> None:
    visit = Visit(home("Study"))
    players.before_position = lambda: visit.playback.observe(home=True)
    assert await visit.leave() == [("sonos_skipped", "Study")]
    assert players.actions[-1] == ("192.0.2.3", "GetPositionInfo")


class Monitor(Capture):
    def __init__(self, path: Path, **rooms: str) -> None:
        self.config = monitored(**rooms)
        self.clock = VirtualClock(datetime(2026, 1, 1, tzinfo=UTC), ZoneInfo("UTC"))
        self.timeline = Timeline(path)
        journal = SilentJournal()
        self.writer = Writer(EventStore(path), self.clock, journal)
        super().__init__(self.config, self.writer, 60, simulated=True)
        self.watch = sonos.MediaWatch(self.config, self.clock, journal, capture=self)
        self.observations: asyncio.Queue[tuple[str, Media]] = asyncio.Queue()
        self.count = len(rooms)

    @override
    def media(self, room: str, device: str, reading: Media, *, elapsed: float) -> bool:
        self.observations.put_nowait((room, reading))
        return super().media(room, device, reading, elapsed=elapsed)

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        async with self.writer.running(), asyncio.TaskGroup() as tasks:
            worker = tasks.create_task(self.watch.run())
            try:
                yield
            finally:
                worker.cancel()

    async def readings(self, seconds: int = 0) -> dict[str, Media]:
        if seconds:
            self.clock.seconds = seconds
            self.watch.rebind(self.config)
        async with asyncio.timeout(5):
            readings = {}
            for _ in range(self.count):
                room, media = await self.observations.get()
                readings[room] = media
            return readings


def monitored(**rooms: str) -> Config:
    return example(
        "circadia",
        {"sonos": {"rooms": rooms, "speaker_ip": "192.0.2.2"}},
    )


async def test_reports_one_transport_per_group_and_volume_per_speaker(
    players: Players, tmp_path: Path
) -> None:
    monitor = Monitor(
        tmp_path / "home.db", kitchen="Kitchen", hallway="Living Room", study="Study"
    )
    async with monitor.running():
        first = await monitor.readings()
        assert players.actions.count(("192.0.2.1", "GetPositionInfo")) == 1
        assert ("192.0.2.2", "GetPositionInfo") not in players.actions
        assert first["kitchen"] == Media(
            state=PlayState.PLAYING,
            source=MediaSource.SPOTIFY,
            title="Late Platform",
            artist="The Glass Map",
            album="Minute Hand",
            queue_position=2,
            volume=0,
            coordinator="kitchen",
            members=("hallway", "kitchen"),
        )
        assert first["hallway"].volume == 14 and first["study"].volume == 36
        assert first["study"].members == ("study",)
        assert await monitor.readings(5) == first
        players.volume["192.0.2.1"] = 24
        assert (await monitor.readings(10))["kitchen"].volume == 24
        players.state = "PAUSED_PLAYBACK"
        paused = await monitor.readings(15)
        assert all(m.state == PlayState.PAUSED for m in paused.values())
    assert all(action.startswith("Get") for _, action in players.actions)
    events = monitor.timeline.events(EventFilter(kind=Kind.MEDIA))
    assert len(events.events) == 7
    assert all(e.event.source == "sonos" for e in events.events)
    periods = monitor.timeline.periods(
        monitor.clock.local(), PeriodFilter(metric=Metric.PLAYING)
    )
    assert len(periods) == 3 and all(p.duration_seconds == 15 for p in periods)


async def test_unavailable_group_does_not_hide_working_speakers_and_recovers(
    players: Players, tmp_path: Path
) -> None:
    monitor = Monitor(
        tmp_path / "home.db", hallway="Living Room", study="Study", kitchen="Kit"
    )
    async with monitor.running():
        initial = await monitor.readings()
        assert initial["hallway"].coordinator is None
        assert initial["kitchen"].state == PlayState.UNKNOWN
        players.unreachable = "192.0.2.1"
        missing = await monitor.readings(5)
        assert missing["hallway"].state == PlayState.UNKNOWN
        assert missing["study"].state == PlayState.PLAYING
        players.unreachable = ""
        players.groups = "invalid"
        unavailable = await monitor.readings(10)
        assert all(m.state == PlayState.UNKNOWN for m in unavailable.values())
        players.groups = _GROUPS.replace('Coordinator="A"', 'Coordinator="B"')
        recovered = await monitor.readings(15)
        assert recovered["hallway"].coordinator == "hallway"
        assert recovered["hallway"].state == PlayState.PLAYING
    _, first = monitor.timeline.periods(
        monitor.clock.local(), PeriodFilter(room="hallway")
    )
    assert first.duration_seconds == 5 and first.ending == Ending.INTERRUPTED


@pytest.mark.parametrize(
    ("uri", "source"),
    [
        ("x-sonos-htastream:input", MediaSource.TV),
        ("x-rincon-stream:line", MediaSource.LINE_IN),
        ("x-rincon-mp3radio://station", MediaSource.RADIO),
        ("https://service.test/track?token=private", MediaSource.STREAM),
        ("x-file-cifs://host/music", MediaSource.LIBRARY),
        ("other:private", MediaSource.UNKNOWN),
    ],
)
async def test_keeps_only_the_source_and_display_metadata(
    players: Players, tmp_path: Path, uri: str, source: MediaSource
) -> None:
    players.uri = uri
    players.metadata = "<item><title>https://host.test/private</title></item>"
    monitor = Monitor(tmp_path / "home.db", kitchen="Kitchen")
    async with monitor.running():
        song = (await monitor.readings())["kitchen"]
        assert song.source == source and song.title is None
        players.state = "STOPPED"
        stopped = (await monitor.readings(5))["kitchen"]
        assert (
            stopped.state == PlayState.STOPPED and stopped.source == MediaSource.UNKNOWN
        )
    page = monitor.timeline.events(EventFilter(kind=Kind.MEDIA))
    for entry in page.events:
        data = entry.model_dump_json()
        assert "192.0.2" not in data and uri not in data and "private" not in data


async def test_config_reload_discards_an_in_flight_playback(
    players: Players, tmp_path: Path
) -> None:
    monitor = Monitor(tmp_path / "home.db", kitchen="Kitchen")
    replacement = monitored(study="Study")

    def reload_config() -> None:
        players.before_position = None
        monitor.rebind(replacement)
        monitor.watch.rebind(replacement)

    players.before_position = reload_config
    async with monitor.running():
        readings = await monitor.readings()
    assert set(readings) == {"study"}
    assert len(monitor.timeline.events(EventFilter(kind=Kind.MEDIA)).events) == 1


async def test_passive_sonos_does_not_contact_speakers_without_recording(
    players: Players,
) -> None:
    config = monitored(kitchen="Kitchen")
    visit = Visit(config)
    watch = sonos.MediaWatch(config, visit.clock, visit, capture=None)
    async with asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(watch.run())
        pause = tasks.create_task(visit.playback.run())
        visit.playback.observe(home=True)
        visit.playback.observe(home=False)
        visit.clock.seconds += 300
        visit.playback.observe(home=False)
        await asyncio.sleep(0)
        worker.cancel()
        pause.cancel()
    assert players.actions == []
