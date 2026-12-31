import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Self

import aiomqtt
import httpx2
import pytest
from fastapi import FastAPI
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.utilities.asgi_transport import StreamingASGITransport

from backend.app import create_app
from backend.features.assistant.infrastructure import broker, reports

_ROOT = Path(__file__).resolve().parents[6]
_READ = "assistant-read-only-for-tests"
_CONTROL = "assistant-control-for-tests"
_PATH = "/api/v1/mcp/"
_ROOM = {"room": "wohnzimmer"}
_HEAT = {**_ROOM, "temperature": 22.5, "duration": "45m"}
_NOW = "2026-12-10T18:00:00Z"


class _Clock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls(2026, 12, 10, 18, tzinfo=UTC).astimezone(tz)


class _Broker:
    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes, int, bool]] = []
        self.topics: list[str] = []
        self.status = b"online"
        self.measured_at = _NOW
        self.online = True

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        pass

    async def subscribe(self, topics: list[tuple[str, int]]) -> None:
        self.topics = [name for name, _ in topics]

    @property
    async def messages(self) -> AsyncIterator[aiomqtt.Message]:
        valve = {"temperature": 19, "measured_at": _NOW, "online": self.online}
        plan = {
            "control": False,
            "target_temperature": 21,
            "mode": "schedule",
            "override_until": None,
            "thermostats": {"heizung": valve},
        }
        climate = {"temperature": 20.5, "temperature_at": self.measured_at}
        state = {"observed_at": _NOW, "climate": climate}
        data = {
            "circadia/v1/rooms/wohnzimmer/heating/state": json.dumps(plan).encode(),
            "circadia/rooms/wohnzimmer/state": json.dumps(state).encode(),
            "circadia/status": self.status,
        }
        for topic, body in data.items():
            if topic in self.topics:
                yield aiomqtt.Message(
                    topic, body, qos=1, retain=True, mid=1, properties=None
                )

    async def publish(
        self, topic: str, payload: bytes, *, qos: int, retain: bool
    ) -> None:
        self.sent.append((topic, payload, qos, retain))


@pytest.fixture
def mqtt(monkeypatch: pytest.MonkeyPatch) -> _Broker:
    mqtt = _Broker()
    monkeypatch.setattr(broker, "broker_client", lambda _: mqtt)
    monkeypatch.setattr(reports, "datetime", _Clock)
    monkeypatch.setenv("MQTT_USERNAME", "assistant")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    return mqtt


@pytest.fixture
def app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> FastAPI:
    monkeypatch.setenv("BACKEND_MCP_READ_TOKEN", _READ)
    monkeypatch.setenv("BACKEND_MCP_CONTROL_TOKEN", _CONTROL)
    monkeypatch.setenv("BACKEND_HOME_DIRECTORY", str(tmp_path))
    config = _ROOT / "config" / getattr(request, "param", "climate.yml")
    monkeypatch.setenv("BACKEND_ENGINE_CONFIG", str(config))
    return create_app()


@asynccontextmanager
async def _client(
    app: FastAPI, token: str
) -> AsyncGenerator[Client[StreamableHttpTransport]]:
    def factory(
        headers: dict[str, str] | None = None,
        timeout: httpx2.Timeout | None = None,
        auth: httpx2.Auth | None = None,
        *,
        follow_redirects: bool = False,
    ) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            transport=StreamingASGITransport(app),
            headers=headers,
            timeout=timeout,
            auth=auth,
            follow_redirects=follow_redirects,
        )

    transport = StreamableHttpTransport(
        "http://testserver" + _PATH,
        headers={"Authorization": f"Bearer {token}"},
        httpx_client_factory=factory,
    )
    async with app.router.lifespan_context(app), Client(transport, timeout=5) as client:
        yield client


async def test_only_the_five_tools_and_configured_aliases(app: FastAPI) -> None:
    async with _client(app, _READ) as client:
        tools = await client.list_tools()
        rooms = await client.call_tool("list_rooms")
        devices = await client.call_tool("list_devices", _ROOM)
        unknown = await client.call_tool(
            "list_devices", {"room": "+"}, raise_on_error=False
        )
    assert {
        tool.name: tool.annotations.read_only_hint if tool.annotations else None
        for tool in tools
    } == {
        "list_rooms": True,
        "list_devices": True,
        "get_temperature": True,
        "set_temperature": False,
        "reset_temperature": False,
    }
    assert rooms.structured_content == {
        "result": [
            {
                "id": "wohnzimmer",
                "name": "wohnzimmer",
                "heating": True,
                "climate_sensor": True,
            }
        ]
    }
    assert devices.structured_content
    items = devices.structured_content["result"]
    assert {item["alias"] for item in items} == {"decke", "tuer", "klima", "heizung"}
    assert "0x0000" not in str(items)
    assert unknown.is_error and "unknown_room" in str(unknown.content)


async def test_access_is_checked_before_broker_use(app: FastAPI, mqtt: _Broker) -> None:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as http:
        assert (await http.post(_PATH)).status_code == 401
        wrong = await http.post(_PATH, headers={"Authorization": "Bearer invalid"})
        assert wrong.status_code == 401
    async with _client(app, _READ) as client:
        for tool, args in [("set_temperature", _HEAT), ("reset_temperature", _ROOM)]:
            denied = await client.call_tool(tool, args, raise_on_error=False)
            assert denied.is_error and "heating_forbidden" in str(denied.content)
    assert not mqtt.topics and not mqtt.sent


async def test_no_endpoint_without_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BACKEND_MCP_READ_TOKEN", raising=False)
    monkeypatch.delenv("BACKEND_MCP_CONTROL_TOKEN", raising=False)
    transport = httpx2.ASGITransport(app=create_app())
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as http:
        assert (await http.post(_PATH)).status_code == 404


@pytest.mark.parametrize("app", ["circadia.yml"], indirect=True)
async def test_unheated_rooms_need_no_broker(app: FastAPI, mqtt: _Broker) -> None:
    async with _client(app, _CONTROL) as client:
        result = await client.call_tool("list_devices")
        assert result.structured_content
        assert {d["room"] for d in result.structured_content["result"]} == {
            "hallway",
            "study",
            "kitchen",
        }
        room = {"room": "study"}
        state = await client.call_tool("get_temperature", room)
        assert (
            state.structured_content and state.structured_content["temperature"] is None
        )
        denied = await client.call_tool("reset_temperature", room, raise_on_error=False)
        assert denied.is_error and "no_heating" in str(denied.content)
    assert not mqtt.topics


async def test_measurement_is_distinct_from_target(app: FastAPI, mqtt: _Broker) -> None:
    async with _client(app, _READ) as client:
        result = await client.call_tool("get_temperature", _ROOM)
        data = result.structured_content
        assert data and data["temperature"] == 20.5 and data["source"] == "klima"
        assert data["target_temperature"] == 21 and data["control"] is False
        mqtt.measured_at = "2026-12-10T12:00:00Z"
        fallback = await client.call_tool("get_temperature", _ROOM)
        data = fallback.structured_content
        assert data and data["temperature"] == 19 and data["source"] == "heizung"
        mqtt.online = False
        missing = await client.call_tool("get_temperature", _ROOM)
        assert (
            missing.structured_content
            and missing.structured_content["temperature"] is None
        )


async def test_only_valid_live_requests_are_sent(app: FastAPI, mqtt: _Broker) -> None:
    async with _client(app, _CONTROL) as client:
        for changes in ({"temperature": 20.3}, {"duration": "25h"}, {"room": "+"}):
            bad = await client.call_tool(
                "set_temperature", _HEAT | changes, raise_on_error=False
            )
            assert bad.is_error
        assert not mqtt.topics
        sent = await client.call_tool("set_temperature", _HEAT)
        reset = await client.call_tool("reset_temperature", _ROOM)
        assert (
            sent.structured_content
            == reset.structured_content
            == {**_ROOM, "status": "published", "control": False}
        )
        mqtt.status = b"offline"
        failed = await client.call_tool("set_temperature", _HEAT, raise_on_error=False)
        assert failed.is_error and "engine_unavailable" in str(failed.content)
    first, second = mqtt.sent
    for topic, _, qos, retain in mqtt.sent:
        assert topic == "circadia/v1/rooms/wohnzimmer/heating/intent"
        assert qos == 1 and not retain
    assert json.loads(first[1]) == {
        "action": "set_temperature",
        "temperature": 22.5,
        "duration": "45m",
    }
    assert json.loads(second[1]) == {"action": "clear_override"}
