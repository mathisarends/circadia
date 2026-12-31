import asyncio
import shutil
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

import structlog

from backend.features.home.application import DayPreview, HomeStore
from backend.features.home.domain import Home, HomeChange, HomeRejectedError
from circadia.config import Config, Document, parse, save
from circadia.day import DayEvent, DayStep, InvalidDay, simulate_day
from circadia.files import HomeFile
from circadia.reconcile import SensorInventory

from .floorplan import FloorPlan, edited_floorplan, parse_floorplan
from .placing import planned
from .reading import HomeReader
from .writing import HomeWriter

logger = structlog.get_logger(__name__)

_CONFIG = "circadia.yml"
_FLOORPLAN = "floorplan.yml"
_FOUND_DEVICES = "devices.json"
_SAMPLE_HOME = Path(__file__).parent / "sample"


class _Texts(NamedTuple):
    config: str
    floorplan: str


class _Files(NamedTuple):
    texts: _Texts
    config: Config
    document: Document
    plan: FloorPlan
    home: Home


class HomeFiles(HomeStore, DayPreview):
    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._last_seen: _Texts | None = None
        self._config: Config | None = None

    @property
    def climate_rooms(self) -> tuple[str, ...]:
        if self._config is None:
            return ()
        return tuple(
            key for key, room in self._config.rooms.items() if room.policy.climate
        )

    async def load(self) -> Home:
        return await asyncio.to_thread(self._load)

    async def reload(self) -> Home | None:
        return await asyncio.to_thread(self._reload)

    async def change(self, change: HomeChange) -> Home:
        return await asyncio.to_thread(self._change, change)

    async def simulate(
        self, day: date | None, events: Sequence[DayEvent]
    ) -> list[DayStep]:
        config = self._config
        if config is None:
            raise RuntimeError("Load the home before simulating it")
        local_day = day or datetime.now(ZoneInfo(config.timezone)).date()
        try:
            return await simulate_day(config, local_day, events)
        except InvalidDay as error:
            raise HomeRejectedError(str(error)) from error

    def _load(self) -> Home:
        if not (self._directory / _CONFIG).exists():
            shutil.copytree(_SAMPLE_HOME, self._directory, dirs_exist_ok=True)
        return self._read(self._texts()).home

    def _reload(self) -> Home | None:
        texts = self._texts()
        if texts == self._last_seen:
            return None
        self._last_seen = texts
        try:
            return self._read(texts).home
        except HomeRejectedError as error:
            logger.warning("home.reload_rejected", reason=error.reason)
            return None

    def _change(self, change: HomeChange) -> Home:
        files = self._read(self._texts())
        try:
            files.home.with_change(change)
            home_file = HomeFile(self._directory / _CONFIG)
            writer = HomeWriter(files.config, files.home, self._found_devices())
            home_file.change(writer.write(change))
            plan = planned(files.plan, change, home_file.config)
            document = edited_floorplan(files.document, plan)
            home_file.save()
            if document.text != files.document.text:
                path = self._directory / _FLOORPLAN
                save(path, files.document.text.encode("utf-8"), document.text)
        except ValueError as error:
            raise HomeRejectedError(str(error)) from error
        return self._read(self._texts()).home

    def _read(self, texts: _Texts) -> _Files:
        try:
            config = parse(texts.config, _CONFIG)
            document, plan = parse_floorplan(_FLOORPLAN, texts.floorplan)
        except ValueError as error:
            raise HomeRejectedError(str(error)) from error
        today = datetime.now(ZoneInfo(config.timezone)).date()
        reader = HomeReader(config, plan, self._found_devices())
        home = reader.read(today)
        self._config = config
        self._last_seen = texts
        return _Files(texts, config, document, plan, home)

    def _texts(self) -> _Texts:
        return _Texts(self._text(_CONFIG), self._text(_FLOORPLAN))

    def _text(self, name: str) -> str:
        path = self._directory / name
        return path.read_bytes().decode("utf-8") if path.exists() else ""

    def _found_devices(self) -> SensorInventory:
        text = self._text(_FOUND_DEVICES)
        return (
            SensorInventory.model_validate_json(text)
            if text
            else SensorInventory(devices=[])
        )
