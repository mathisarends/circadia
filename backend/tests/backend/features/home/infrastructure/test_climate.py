from datetime import UTC, datetime, tzinfo
from typing import Self

import pytest

from backend.features.home.domain import RoomClimate
from backend.features.home.infrastructure import climate
from circadia.config import MqttSettings

_NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)


class _Clock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(_NOW.timestamp(), tz)


async def test_only_live_readings_reach_the_floor_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def report(room: str, _settings: MqttSettings) -> dict[str, object]:
        if room == "offline":
            raise ValueError("Offline")
        return {
            "observed_at": "2025-12-30T12:00:00+00:00"
            if room == "old"
            else _NOW.isoformat(),
            "climate": {"temperature": 21.5, "humidity": 65, "advice": "ventilate"},
        }

    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr(climate, "read_room", report)
    monkeypatch.setattr(climate, "datetime", _Clock)
    readings = await climate.read_climate(("study", "old", "offline"))
    assert readings == {"study": RoomClimate(21.5, 65, "ventilate")}
