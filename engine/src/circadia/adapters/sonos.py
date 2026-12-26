import asyncio
from ipaddress import IPv4Address

from sonosify import (
    DiscoveryError,
    SonosifyError,
    SonosSystem,
    SpeakerClient,
    SpeakerInfo,
    TransportState,
    discover,
)
from sonosify.discovery import regrouped

from circadia.application import Clock, Journal
from circadia.config import Config
from circadia.domain import Departure

_REQUEST_SECONDS = 3
_DISCOVERY_SECONDS = 10
_EXTERNAL_INPUTS = ("x-sonos-htastream:", "x-rincon-stream:")
_ERRORS = (SonosifyError, OSError, ValueError)


async def list_speakers(speaker_ip: IPv4Address | None) -> list[dict[str, str]]:
    try:
        system = await _household(speaker_ip)
    except _ERRORS as exc:
        raise ValueError(
            "Cannot read Sonos rooms. Check the network or use --speaker-ip."
        ) from exc
    return [
        {
            "room": player.room_name,
            "coordinator": system.coordinator_for(player).room_name,
        }
        for player in system.speakers
    ]


class Playback:
    def __init__(
        self, config: Config, clock: Clock, journal: Journal, *, control: bool
    ) -> None:
        self._clock = clock
        self._journal = journal
        self._control = control
        self._ready = asyncio.Event()
        self._devices = config.home.presence.devices
        self._settings = config.home.sonos
        self._departure = Departure(self._settings.after) if self._settings else None

    def rebind(self, config: Config) -> None:
        devices = config.home.presence.devices
        if self._devices != devices or self._settings != config.home.sonos:
            self._ready.clear()
            self._devices = devices
            self._settings = config.home.sonos
            self._departure = (
                Departure(self._settings.after) if self._settings else None
            )

    def observe(self, *, home: bool | None) -> None:
        if self._departure is None:
            return
        if home is not False:
            self._ready.clear()
        if self._departure.confirmed(self._clock.elapsed(), home=home):
            self._ready.set()

    async def run(self) -> None:
        while True:
            await self._ready.wait()
            settings = self._settings
            if settings is None or not self._ready.is_set():
                continue
            try:
                system = await _household(settings.speaker_ip)
                groups = self._groups(system, settings.pause_on_leave)
                async with asyncio.TaskGroup() as tasks:
                    for coordinator in groups:
                        tasks.create_task(self._pause(coordinator))
            except _ERRORS as exc:
                self._journal.record("sonos_unavailable", "", error=type(exc).__name__)
            self._ready.clear()

    def _groups(self, system: SonosSystem, rooms: tuple[str, ...]) -> set[SpeakerInfo]:
        groups = set()
        for room in rooms:
            try:
                member = system.find(room)
            except SonosifyError as exc:
                self._journal.record(
                    "sonos_unavailable", room, error=type(exc).__name__
                )
                continue
            if member.room_name.casefold() != room.casefold():
                self._journal.record("sonos_unavailable", room, error="NoExactMatch")
                continue
            groups.add(system.coordinator_for(member))
        return groups

    async def _pause(self, coordinator: SpeakerInfo) -> None:
        room = coordinator.room_name
        try:
            async with SpeakerClient.from_speaker(
                coordinator, timeout_seconds=_REQUEST_SECONDS
            ) as player:
                transport = await player.get_transport_info()
                if transport.state != TransportState.PLAYING:
                    self._journal.record("sonos_skipped", room, reason="not_playing")
                    return
                position = await player.get_position_info()
                uri = position.track_uri.casefold()
                if not uri or uri.startswith(_EXTERNAL_INPUTS):
                    self._journal.record("sonos_skipped", room, reason="source")
                    return
                if not self._ready.is_set():
                    self._journal.record("sonos_skipped", room, reason="cancelled")
                    return
                if self._control:
                    await player.pause()
                    self._journal.record("sonos_paused", room)
                else:
                    self._journal.record("sonos_would_pause", room)
        except _ERRORS as exc:
            self._journal.record("sonos_unavailable", room, error=type(exc).__name__)


async def _household(speaker_ip: IPv4Address | None) -> SonosSystem:
    async with asyncio.timeout(_DISCOVERY_SECONDS):
        if speaker_ip is None:
            return await discover(timeout_seconds=_REQUEST_SECONDS)
        async with SpeakerClient(
            str(speaker_ip), timeout_seconds=_REQUEST_SECONDS
        ) as player:
            system = await regrouped(
                SonosSystem((), ()), player, include_invisible=False
            )
        if system is None or not system.speakers:
            raise DiscoveryError("Missing Sonos group information")
        return system
