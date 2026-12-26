from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from homes import example

from circadia.adapters.timeline import (
    Audience,
    EventFilter,
    EventStore,
    SpeakerReport,
    Timeline,
)
from circadia.config import Config

_NOW = datetime(2026, 12, 26, 17, tzinfo=UTC)


@pytest.fixture
def home() -> Config:
    presence = {"accept_speakers": True, "people": {"alex": {}}}
    return example("circadia", {"presence": presence})


def test_external_evidence_is_opt_in_and_tied_to_the_configured_home(
    home: Config,
) -> None:
    report = _report()
    with pytest.raises(ValueError, match="Unregistered"):
        report.observation(example("circadia"), _NOW)
    with pytest.raises(ValueError, match="Unregistered"):
        report.model_copy(update={"person": "other"}).observation(home, _NOW)
    with pytest.raises(ValueError, match="Unknown"):
        report.model_copy(update={"room": "other"}).observation(home, _NOW)
    with pytest.raises(ValueError, match="window"):
        report.observation(home, _NOW + timedelta(seconds=61))
    with pytest.raises(ValueError, match="window"):
        report.observation(home, _NOW - timedelta(seconds=6))


def test_untrusted_fields_and_invalid_confidence_are_rejected() -> None:
    raw = _report().model_dump()
    for change in (
        {"audio": "no"},
        {"confidence": 1.1},
        {"confidence": True},
        {"occurred_at": "2026-01-01"},
    ):
        with pytest.raises(ValueError):
            SpeakerReport.model_validate({**raw, **change})


def test_retry_keeps_first_observation_and_never_poisons_a_batch(
    home: Config, tmp_path: Path
) -> None:
    database = tmp_path / "history.db"
    report = _report()
    event = report.observation(home, _NOW)
    changed = report.model_copy(update={"confidence": 0.2}).observation(home, _NOW)
    later = report.model_copy(update={"id": UUID(int=2)}).observation(home, _NOW)
    saved = EventStore(database).append([event, event, changed, later], now=_NOW)
    assert len(saved) == 2
    assert not Timeline(database).events().events
    history = Timeline(database).events(EventFilter(audience=Audience.PEOPLE))
    assert history.events[0].event == event
    assert event.correlation_id == str(report.id)


def _report() -> SpeakerReport:
    return SpeakerReport(
        id=UUID(int=1), occurred_at=_NOW, room="hallway", person="alex", confidence=0.95
    )
