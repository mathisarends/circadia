import asyncio
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from homes import example

from circadia.adapters import fritz
from circadia.adapters.offline import SilentJournal, VirtualClock
from circadia.adapters.timeline import PersonPresence, Profiles
from circadia.config import ConfigError
from circadia.heating import PresenceEvent


def test_each_device_has_one_owner() -> None:
    people = {"alex": {"devices": ["phone"]}, "sam": {"devices": ["Phone"]}}
    with pytest.raises(ConfigError, match="only one person"):
        example("circadia", {"presence": {"people": people}})
    with pytest.raises(ConfigError, match="every person"):
        example(
            "circadia",
            {"presence": {"people": {"sam": {}}, "infer_single_occupant": True}},
        )
    with pytest.raises(ConfigError, match=r"presence\.people"):
        example("circadia", {"presence": {"accept_speakers": True}})


def test_multiple_phones_and_debounced_departure() -> None:
    presence = {
        "people": {
            "alex": {"devices": ["Phone", "work"]},
            "sam": {"devices": ["second"]},
        },
        "away_after": "60s",
    }
    clock = _clock()
    updates: list[PersonPresence] = []
    profiles = Profiles(
        example("circadia", {"presence": presence}), clock, updates.append
    )
    profiles.observe({"phone": True, "work": None, "second": False})
    profiles.observe({"phone": False, "work": False, "second": True})
    clock.seconds = 59
    profiles.observe({"phone": False, "work": False, "second": True})
    assert [(item.person, item.home) for item in updates] == [
        ("alex", True),
        ("sam", False),
        ("sam", True),
    ]
    clock.seconds = 60
    profiles.observe({"phone": False, "work": False, "second": True})
    assert updates[-1] == PersonPresence(person="alex", home=False)
    clock.seconds = 90
    profiles.observe({"phone": True, "work": False, "second": True})
    assert updates[-1] == PersonPresence(person="alex", home=True)
    clock.seconds = 120
    profiles.observe({"phone": False, "second": True})
    assert updates[-1] == PersonPresence(person="alex", home=None)
    assert "work" not in repr(updates)


def test_short_wifi_dropout_does_not_count_as_leaving() -> None:
    presence = {"people": {"alex": {"devices": ["phone"]}}, "away_after": "60s"}
    updates: list[PersonPresence] = []
    clock = _clock()
    profiles = Profiles(
        example("circadia", {"presence": presence}), clock, updates.append
    )
    for seconds, active in (
        (0, True),
        (30, False),
        (60, True),
        (90, False),
        (120, False),
    ):
        clock.seconds = seconds
        profiles.observe({"phone": active})
    assert updates == [PersonPresence(person="alex", home=True)]
    clock.seconds = 150
    profiles.observe({"phone": False})
    assert updates[-1].home is False


async def test_tracking_extra_people_preserves_the_automation_device_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Router:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def get_hosts_info(self) -> list[dict[str, object]]:
            return [
                {"name": "personal", "mac": "one", "status": True},
                {"name": "legacy", "mac": "two", "status": False},
            ]

    monkeypatch.setattr(fritz, "FritzHosts", Router)
    monkeypatch.setenv("FRITZ_USERNAME", "fake")
    monkeypatch.setenv("FRITZ_PASSWORD", "fake")
    people = {"alex": {"devices": ["Personal"]}, "sam": {"devices": ["missing"]}}
    config = example(
        "circadia", {"presence": {"people": people, "devices": ["legacy"]}}
    )
    updates: list[PersonPresence] = []
    observed: asyncio.Queue[PresenceEvent] = asyncio.Queue()
    watch = fritz.PhoneWatch(
        config.home.presence.devices,
        observed.put_nowait,
        SilentJournal(),
        profiles=Profiles(config, _clock(), updates.append),
    )
    async with asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(watch.run())
        event = await asyncio.wait_for(observed.get(), 4)
        worker.cancel()
    assert event.home is False
    assert [(item.person, item.home) for item in updates] == [
        ("alex", True),
        ("sam", None),
    ]


def _clock() -> VirtualClock:
    return VirtualClock(datetime(2026, 12, 26, tzinfo=UTC), ZoneInfo("UTC"))
