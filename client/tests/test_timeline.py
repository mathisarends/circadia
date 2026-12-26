from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from circadia_client import (
    Action,
    AuthContext,
    CircadiaClient,
    ClientAuth,
    IntentSchema,
    Kind,
    Light,
    Metric,
    TimelineForbiddenError,
    TimelineUnauthenticatedError,
)

from backend.app import create_app
from circadia.history import inspect_timeline

_ROOT = Path(__file__).resolve().parents[2]
_TOKEN = "test-a-standalone-reader-client"


@dataclass(slots=True)
class _Reader:
    token: str = _TOKEN
    renewals: int = 0

    async def credentials(self, context: AuthContext) -> dict[str, str]:
        assert context.transport == "http"
        return {"Authorization": f"Bearer {self.token}"}

    async def renew(self, _context: AuthContext) -> bool:
        self.renewals += 1
        self.token = _TOKEN
        return True


@pytest.fixture
def reader() -> _Reader:
    return _Reader()


@pytest.fixture
async def sdk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reader: _Reader
) -> AsyncIterator[CircadiaClient]:
    trace = _ROOT / "examples" / "kitchen.jsonl"
    database = tmp_path / "home.db"
    list(inspect_timeline(database, after=0, simulate=trace, rebuild=False))
    monkeypatch.setenv("BACKEND_HOME_DIRECTORY", str(tmp_path / "preview"))
    monkeypatch.setenv("BACKEND_TIMELINE", str(database))
    monkeypatch.setenv("BACKEND_TIMELINE_READ_TOKEN", _TOKEN)
    app = create_app()
    transport = httpx2.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=transport) as connection,
        CircadiaClient(
            "http://circadia.test",
            http_client=connection,
            auth=ClientAuth(
                get_credentials=reader.credentials,
                on_credentials_expired=reader.renew,
            ),
        ) as client,
    ):
        yield client


async def test_consistent_snapshot_and_resumption(sdk: CircadiaClient) -> None:
    home = await sdk.timeline.state(room="kitchen")
    assert home.rooms[0].lamps[0].brightness == 42
    first = await sdk.timeline.events(kind=Kind.LIGHT_CHANGED, limit=1)
    assert first.has_more
    rest = await sdk.timeline.events(after=first.cursor, kind=Kind.LIGHT_CHANGED)
    assert rest.cursor == home.cursor and not rest.has_more
    manual, off = (entry.event for entry in rest.events)
    assert manual.id == UUID("40000000-0000-4000-8000-000000000004")
    assert isinstance(manual.payload, Light) and manual.payload.origin == "manual"
    assert isinstance(off.payload, Light) and off.payload.on is False


async def test_typed_times_and_durations(sdk: CircadiaClient) -> None:
    since = datetime(2026, 12, 26, 17, 8, tzinfo=UTC)
    (visit,) = await sdk.timeline.periods(since=since, metric=Metric.ROOM_VISIT)
    assert visit.duration_seconds == 720
    assert visit.started_at < since
    assert visit.ended_at is not None and visit.ended_at > since


async def test_reader_retries_after_renewing_an_unknown_token(
    sdk: CircadiaClient, reader: _Reader
) -> None:
    reader.token = "expired"
    home = await sdk.timeline.state(room="kitchen")
    assert home.rooms[0].room == "kitchen"
    assert reader.renewals == 1


async def test_client_does_not_replay_a_command_after_renewal(
    sdk: CircadiaClient, reader: _Reader
) -> None:
    reader.token = "expired"
    with pytest.raises(TimelineUnauthenticatedError):
        await sdk.timeline.request(room="hallway", body=IntentSchema(action=Action.OFF))
    assert reader.renewals == 1
    assert (await sdk.timeline.state()).rooms


async def test_read_only_client_receives_typed_denial(
    sdk: CircadiaClient, reader: _Reader
) -> None:
    with pytest.raises(TimelineForbiddenError):
        await sdk.timeline.request(room="hallway", body=IntentSchema(action=Action.OFF))
    assert reader.renewals == 0
