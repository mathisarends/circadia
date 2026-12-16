"""The offline API reads the engine's database without starting another recorder."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi_canon.integrations.websockets.testing import RpcTestClient, RpcTestError
from homes import write_example
from hueify import LightEvent

from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.adapters.recording import recording
from circadia.application import Engine, correlated
from circadia.config import load
from circadia.domain import ManualLightChangeEvent, SensorReportEvent, ZigbeeBridgeAvailabilityEvent
from server.app import SESSION_PATH, create_app
from server.infrastructure.di import ApiOptions

START = datetime(2026, 12, 16, 8, tzinfo=UTC)
RANGE = {"start": START.isoformat(), "end": "2026-12-16T08:10:00Z", "room": "hallway"}


@pytest.mark.parametrize("enabled", [False, True])
async def test_history_does_not_create_a_database_or_break_the_feed(
    tmp_path: Path, enabled: bool
) -> None:
    db = tmp_path / "events.db"
    settings = {"path": db.as_posix(), "api": enabled}
    config = await asyncio.to_thread(write_example, tmp_path, "circadia", {"history": settings})
    app = create_app(ApiOptions(config=config, offline=True))
    async with app.router.lifespan_context(app), RpcTestClient(app, SESSION_PATH) as rpc:
        with pytest.raises(RpcTestError) as caught:
            await rpc.request("history.events", RANGE)
        assert caught.value.code == "history_unavailable"
        assert (await rpc.request("home.snapshot"))["seq"] == 0
    assert not db.exists()


async def test_history_pages_explain_and_reconstruct_without_exposing_raw_data(
    tmp_path: Path,
) -> None:
    db = tmp_path / "events.db"
    path = await asyncio.to_thread(
        write_example, tmp_path, "circadia", {"history": {"path": db.as_posix(), "api": True}}
    )
    config = load(path)
    clock = VirtualClock(START, ZoneInfo(config.timezone))
    room = "hallway"
    sensor = next(iter(config.sensors_for(room)))
    lamp = str(config.lights_for(room)[0])
    async with recording(config, clock) as writer:
        assert writer is not None
        engine = Engine(config.policies(), clock, RecordingLights(), NoPublisher(), writer)
        with correlated("screen-42"):
            writer.record("intent", room, topic="local", payload={"action": "off"}, retained=False)
            writer.record("light_error", room, error="sensitive bridge information")
        await engine.handle(room, ZigbeeBridgeAvailabilityEvent(True))
        writer.observe(room, SensorReportEvent(sensor, True, 32))
        writer.record(
            "hue", room, event=LightEvent.model_validate({"id": lamp, "on": {"on": True}})
        )
        clock.seconds = 5
        writer.observe(room, ManualLightChangeEvent(False, lamp))
        writer.record(
            "hue", room, event=LightEvent.model_validate({"id": lamp, "on": {"on": False}})
        )
    app = create_app(ApiOptions(config=path, offline=True))
    async with app.router.lifespan_context(app), RpcTestClient(app, SESSION_PATH) as rpc:
        first = await rpc.request("history.events", {**RANGE, "limit": 2})
        assert first["next_after_id"] == 2
        second = await rpc.request("history.events", {**RANGE, "after_id": first["next_after_id"]})
        assert [row["id"] for row in second["events"]] == [3, 4, 5, 6, 7]
        assert second["next_after_id"] is None
        chain = await rpc.request("history.explain", {"event_id": 1})
        assert [row["correlation_id"] for row in chain] == ["screen-42", "screen-42"]
        assert chain[0]["action"] == "off"
        assert "sensitive" not in json.dumps(chain) and lamp not in json.dumps(second)
        view = await rpc.request("history.snapshot", {"at": START.isoformat(), "room": room})
        hall = view["rooms"][room]
        assert hall["lamps"]["ceiling"]["on"] is True
        assert hall["sensors"]["door"]["lux"] == 32
        assert hall["status"]["reason"] == "unknown_presence"
        weekly = await rpc.request("history.statistics", RANGE)
        assert weekly[0]["manual_corrections"] == 1
        with pytest.raises(RpcTestError) as missing:
            await rpc.request("history.explain", {"event_id": 404})
        assert missing.value.code == "event_not_found"
        with pytest.raises(RpcTestError) as invalid:
            await rpc.request("history.events", {**RANGE, "end": START.isoformat()})
        assert invalid.value.code == "invalid_history_range"
        assert (await rpc.request("home.snapshot"))["seq"] == 0
    local = await asyncio.to_thread(
        write_example, tmp_path, "circadia", {"history": {"path": db.as_posix()}}
    )
    app = create_app(ApiOptions(config=local, offline=True))
    async with app.router.lifespan_context(app), RpcTestClient(app, SESSION_PATH) as rpc:
        with pytest.raises(RpcTestError) as disabled:
            await rpc.request("history.events", RANGE)
        assert disabled.value.code == "history_unavailable"
