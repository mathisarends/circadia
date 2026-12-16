"""Build the services from the configuration, and follow the home while the API runs."""

import asyncio
import logging
from collections.abc import AsyncGenerator, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dishka import Provider, Scope, provide
from fastapi_canon import Inject
from pydantic import ValidationError

from circadia.adapters.clock import SystemClock
from circadia.adapters.hue import open_bridge
from circadia.adapters.journal import JsonLog
from circadia.application import Clock, Journal
from circadia.config import Config, MqttSettings, load
from circadia_server.adapters.floorplan_file import FloorplanFile
from circadia_server.adapters.lamp_status import LampFeed
from circadia_server.adapters.room_client import RoomClient
from circadia_server.adapters.sensor_status import SensorFeed, sensor_transport
from circadia_server.home_control import FloorplanEditor, FloorplanStore, RoomControl
from circadia_server.home_view import HomeView, RoomInfo, SensorInfo

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class ApiOptions:
    config: Path = Path("config/circadia.yaml")
    # Next to the configuration unless given.
    floorplan: Path | None = None
    # The built dashboard, served next to the API.
    assets: Path | None = None
    # Without Hue and MQTT: the floor plan and the preview still work.
    offline: bool = False

    @property
    def floorplan_file(self) -> Path:
        return self.floorplan or self.config.with_name("floorplan.yaml")


class Services(Provider):
    """One instance of each service for the lifetime of the app, created on first use."""

    scope = Scope.APP

    def __init__(self, options: ApiOptions) -> None:
        super().__init__()
        self._options = options

    @provide
    def options(self) -> ApiOptions:
        return self._options

    @provide
    def config(self) -> Config:
        return load(self._options.config)

    @provide
    def clock(self, config: Config) -> Clock:
        return SystemClock(ZoneInfo(config.timezone))

    @provide
    def journal(self, clock: Clock) -> Journal:
        return JsonLog(clock)

    @provide
    def store(self) -> FloorplanStore:
        return FloorplanFile(self._options.floorplan_file)

    @provide
    async def view(self, config: Config, clock: Clock, store: FloorplanStore) -> HomeView:
        return HomeView(_room_infos(config), await store.load(), clock)

    @provide
    def editor(self, view: HomeView, store: FloorplanStore) -> FloorplanEditor:
        return FloorplanEditor(view, store)

    @provide
    def room_client(
        self, config: Config, view: HomeView, clock: Clock, journal: Journal
    ) -> RoomClient:
        return RoomClient(config, view, clock, journal)

    @provide
    def control(self, view: HomeView, room_client: RoomClient) -> RoomControl:
        return RoomControl(view.rooms, room_client)


@asynccontextmanager
async def follow_home(
    options: Inject[ApiOptions],
    config: Inject[Config],
    view: Inject[HomeView],
    room_client: Inject[RoomClient],
    journal: Inject[Journal],
) -> AsyncGenerator[None]:
    """Follow the lamps, the sensors and the engine until the app stops."""
    if options.offline:
        yield
        return
    try:
        settings = MqttSettings()
    except ValidationError:
        raise ValueError("Set MQTT_USERNAME and MQTT_PASSWORD, or start with --offline") from None
    async with (
        open_bridge() as bridge,
        _running(
            LampFeed(bridge, config, view).run(),
            SensorFeed(config, view, journal).run(sensor_transport(settings)),
            room_client.run(settings),
        ),
    ):
        yield


def _room_infos(config: Config) -> tuple[RoomInfo, ...]:
    """The configured rooms with the names people use for them and their devices."""
    return tuple(
        RoomInfo(
            id=key,
            name=room.label,
            lamps=tuple(room.settings.lamps),
            sensors=tuple(
                SensorInfo(name, sensor.detects) for name, sensor in room.settings.sensors.items()
            ),
            scenes=tuple(room.scenes),
            modes=tuple(room.settings.modes),
        )
        for key, room in config.rooms.items()
    )


@asynccontextmanager
async def _running(*jobs: Coroutine[object, object, None]) -> AsyncGenerator[None]:
    """Run the jobs in the background and cancel them on the way out."""
    tasks = [asyncio.create_task(job) for job in jobs]
    for task in tasks:
        task.add_done_callback(_note_failure)
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _note_failure(task: asyncio.Task[None]) -> None:
    # The sources reconnect by themselves. One that stops has met a bug, and the
    # screens would silently fall behind without this note.
    if not task.cancelled() and (error := task.exception()) is not None:
        _LOG.error("A live source stopped", exc_info=error)
