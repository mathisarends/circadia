import asyncio
from collections.abc import Mapping
from contextlib import suppress
from copy import replace
from ipaddress import IPv4Address

from sonosify import (
    DiscoveryError,
    PlaybackState,
    SonosifyError,
    SonosSystem,
    SpeakerClient,
    SpeakerInfo,
    TransportState,
    discover,
)
from sonosify.discovery import regrouped

from circadia.adapters.timeline import Capture, Media, MediaSource, PlayState
from circadia.application import Clock, Journal
from circadia.config import Config
from circadia.domain import Departure

_SOURCES = {
    "x-sonos-spotify": MediaSource.SPOTIFY,
    "spotify": MediaSource.SPOTIFY,
    "x-sonos-htastream": MediaSource.TV,
    "x-rincon-stream": MediaSource.LINE_IN,
    "x-rincon-mp3radio": MediaSource.RADIO,
    "x-sonosapi-stream": MediaSource.RADIO,
    "x-sonosapi-radio": MediaSource.RADIO,
    "x-file-cifs": MediaSource.LIBRARY,
    "file": MediaSource.LIBRARY,
    "http": MediaSource.STREAM,
    "https": MediaSource.STREAM,
    "x-sonos-http": MediaSource.STREAM,
}
_POLL_SECONDS = 5
_REQUEST_SECONDS = 3
_MAX_VOLUME = 100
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
        if (
            self._departure is None
            or not self._settings
            or not self._settings.pause_on_leave
        ):
            return
        if home is not False:
            self._ready.clear()
        if self._departure.confirmed(self._clock.elapsed(), home=home):
            self._ready.set()

    async def run(self) -> None:
        while True:
            await self._ready.wait()
            settings = self._settings
            if (
                settings is None
                or not settings.pause_on_leave
                or not self._ready.is_set()
            ):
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


class MediaWatch:
    def __init__(
        self, config: Config, clock: Clock, journal: Journal, *, capture: Capture | None
    ) -> None:
        self._settings = config.home.sonos
        self._clock = clock
        self._journal = journal
        self._capture = capture
        self._address: IPv4Address | None = None
        self._changed = asyncio.Event()

    def rebind(self, config: Config) -> None:
        self._settings = config.home.sonos
        self._address = None
        self._changed.set()

    async def run(self) -> None:
        while True:
            if await self._sample():
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._changed.wait(), _POLL_SECONDS)
            else:
                await self._changed.wait()

    async def _sample(self) -> bool:
        self._changed.clear()
        settings = self._settings
        if not settings or not settings.rooms or self._capture is None:
            return False
        readings: dict[str, Media] = {}
        try:
            system = await _household(settings.speaker_ip or self._address)
            if system.speakers:
                self._address = IPv4Address(system.speakers[0].ip)
                readings = await _read_rooms(system, settings.rooms)
        except _ERRORS:
            self._address = None
        if self._changed.is_set():
            return True
        elapsed = self._clock.elapsed()
        for room, device in settings.rooms.items():
            reading = readings.get(room, _UNKNOWN)
            sent = self._capture.media(room, device, reading, elapsed=elapsed)
            if sent and reading.state == PlayState.UNKNOWN:
                self._journal.record(
                    "sonos_unavailable", room, error="NoPlaybackReading"
                )
        return True


_UNKNOWN = Media(state=PlayState.UNKNOWN)


async def _read_rooms(
    system: SonosSystem, rooms: Mapping[str, str]
) -> dict[str, Media]:
    groups: dict[SpeakerInfo, dict[str, SpeakerInfo]] = {}
    for room, label in rooms.items():
        try:
            member = system.find(label)
        except SonosifyError:
            continue
        if member.room_name.casefold() != label.casefold():
            continue
        leader = system.coordinator_for(member)
        if member.coordinator_uid and leader.uid != member.coordinator_uid:
            continue
        groups.setdefault(leader, {})[room] = member
    async with asyncio.TaskGroup() as tasks:
        playback = {leader: tasks.create_task(_playing(leader)) for leader in groups}
        volumes = {}
        for members in groups.values():
            for room, speaker in members.items():
                volumes[room] = tasks.create_task(_volume(speaker))
    results = {}
    for leader, members in groups.items():
        group = playback[leader].result()
        coordinator = next(
            (name for name, player in members.items() if player == leader), None
        )
        for room in members:
            volume = volumes[room].result()
            results[room] = replace(
                group if volume is not None else _UNKNOWN,
                coordinator=coordinator,
                members=tuple(sorted(members)),
                volume=volume,
            )
    return results


async def _volume(speaker: SpeakerInfo) -> int | None:
    try:
        async with SpeakerClient.from_speaker(
            speaker, timeout_seconds=_REQUEST_SECONDS
        ) as player:
            value = await player.get_volume()
            if 0 <= value <= _MAX_VOLUME:
                return value
    except _ERRORS:
        return None
    return None


async def _playing(speaker: SpeakerInfo) -> Media:
    try:
        async with SpeakerClient.from_speaker(
            speaker, timeout_seconds=_REQUEST_SECONDS
        ) as player:
            playback = await player.now_playing()
            return _media(playback)
    except _ERRORS:
        return _UNKNOWN


def _media(playback: PlaybackState) -> Media:
    match playback.state:
        case TransportState.PLAYING:
            state = PlayState.PLAYING
        case TransportState.PAUSED_PLAYBACK:
            state = PlayState.PAUSED
        case TransportState.STOPPED | TransportState.NO_MEDIA_PRESENT:
            return Media(state=PlayState.STOPPED)
        case _:
            return _UNKNOWN
    track = playback.track
    if not track:
        return Media(state=state)
    return Media(
        state=state,
        source=_source(track.uri),
        title=_label(track.title),
        artist=_label(track.creator),
        album=_label(track.album),
        queue_position=track.position,
    )


def _label(value: str) -> str | None:
    text = value.strip()
    if "://" in text or text.casefold().startswith(
        ("x-sonos-", "x-rincon-", "spotify:")
    ):
        return None
    return text or None


def _source(uri: str) -> MediaSource:
    scheme = uri.partition(":")[0].casefold()
    return _SOURCES.get(scheme, MediaSource.UNKNOWN)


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
