from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Self

import pytest

from backend.features.home.domain import RoomClimate
from backend.features.home.infrastructure import climate
from backend.features.home.infrastructure.climate import EngineClimate
from backend.features.home.infrastructure.files import HomeFiles
from circadia.config import MqttSettings

_NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)
_CLIMATE_SENSORS = {
    "sensors: [Präsenzsensor]": "sensors: [Präsenzsensor, Büroklima]",
    "sensors: [Türsensor, Flursensor]": "sensors: [Türsensor, Flursensor, Flurklima]",
    "sensors: []": "sensors: [Bettsensor, Schlafklima]",
    "    Präsenzsensor: {": """\
    Büroklima: {alias: klima1, detects: climate}
    Flurklima: {alias: klima2, detects: climate}
    Schlafklima: {alias: klima3, detects: climate}
    Bettsensor: {alias: bett, detects: motion}
    Präsenzsensor: {""",
    "  zigbee:\n": """\
  zigbee:
    Büroklima: "0x0000000000000011"
    Flurklima: "0x0000000000000012"
    Schlafklima: "0x0000000000000013"
    Bettsensor: "0x0000000000000014"
""",
}

type _Report = Callable[[str, MqttSettings], Awaitable[dict[str, object]]]


class _Clock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(_NOW.timestamp(), tz)


@pytest.fixture
async def files(tmp_path: Path) -> HomeFiles:
    files = HomeFiles(tmp_path)
    await files.load()
    config = tmp_path / "circadia.yml"
    text = config.read_text(encoding="utf-8")
    for before, after in _CLIMATE_SENSORS.items():
        text = text.replace(before, after)
    config.write_text(text, encoding="utf-8")
    await files.reload()
    return files


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> Callable[[_Report], None]:
    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr(climate, "datetime", _Clock)

    def answer(report: _Report) -> None:
        monkeypatch.setattr(climate, "read_room", report)

    return answer


def _measured(observed_at: str) -> dict[str, object]:
    return {
        "observed_at": observed_at,
        "climate": {"temperature": 21.5, "humidity": 65, "advice": "ventilate"},
    }


async def test_only_live_readings_reach_the_floor_plan(
    files: HomeFiles, answer: Callable[[_Report], None]
) -> None:
    async def report(room: str, _settings: MqttSettings) -> dict[str, object]:
        if room == "schlafzimmer":
            raise ValueError("Offline")
        is_old = room == "flur"
        return _measured("2025-12-30T12:00:00+00:00" if is_old else _NOW.isoformat())

    answer(report)

    readings = await EngineClimate(files).latest()

    assert readings == {"arbeitszimmer": RoomClimate(21.5, 65, "ventilate")}


async def test_readings_for_rooms_that_changed_meanwhile_are_dropped(
    files: HomeFiles, answer: Callable[[_Report], None], tmp_path: Path
) -> None:
    config = tmp_path / "circadia.yml"
    without_hallway = config.read_text(encoding="utf-8").replace(", Flurklima]", "]")

    async def report(_room: str, _settings: MqttSettings) -> dict[str, object]:
        return _measured(_NOW.isoformat())

    async def report_after_an_edit(
        room: str, settings: MqttSettings
    ) -> dict[str, object]:
        if room == "flur":
            config.write_text(without_hallway, encoding="utf-8")
            await files.reload()
        return await report(room, settings)

    answer(report_after_an_edit)
    during_the_edit = await EngineClimate(files).latest()
    answer(report)
    afterwards = await EngineClimate(files).latest()

    assert during_the_edit is None
    assert afterwards is not None
    assert afterwards.keys() == {"arbeitszimmer", "schlafzimmer"}
