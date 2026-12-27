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


def test_reload_keeps_pending_departures_only_for_unchanged_profiles() -> None:
    people = {"alex": {"devices": ["phone"]}, "sam": {"devices": ["old"]}}
    presence = {"people": people, "away_after": "1m", "publish_people": True}
    clock = _clock()
    initial = Profiles(example("adaptive", {"presence": presence}), clock)
    watch = fritz.PhoneWatch((), lambda _: None, SilentJournal(), profiles=initial)
    initial.observe({"phone": True, "old": True})
    clock.seconds = 30
    initial.observe({"phone": False, "old": False})

    updated = example(
        "adaptive",
        {
            "presence": presence,
            "presence/people/sam/devices": ["new"],
            "rooms/studio/name": "Office",
        },
    )
    history: list[PersonPresence] = []
    live: list[PersonPresence] = []
    profiles = Profiles(updated, clock, history.append)
    profiles.live = live.append
    watch.rebind((), profiles=profiles)
    clock.seconds = 60
    profiles.observe({"phone": False, "new": False})
    assert history == live
    assert {item.person: item.home for item in live} == {"alex": True, "sam": False}
    clock.seconds = 90
    profiles.observe({"phone": False, "new": False})
    assert history[-1] == PersonPresence(person="alex", home=False)


def test_unknown_restarts_confirmation_without_claiming_home_or_away() -> None:
    presence = {"people": {"alex": {"devices": ["phone"]}}, "away_after": "5m"}
    updates: list[PersonPresence] = []
    clock = _clock()
    profiles = Profiles(
        example("circadia", {"presence": presence}), clock, updates.append
    )
    for seconds, active in (
        (0, True),
        (30, None),
        (60, False),
        (90, True),
        (120, False),
        (390, None),
        (420, False),
        (719, False),
    ):
        clock.seconds = seconds
        profiles.observe({"phone": active})
    assert [item.home for item in updates] == [True, None, True, None]
    clock.seconds = 720
    profiles.observe({"phone": False})
    assert [item.home for item in updates] == [True, None, True, None, False]


@pytest.fixture
def router_polls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    polls: list[str] = []

    class Router:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def get_hosts_info(self) -> list[dict[str, object]]:
            polls.append("inventory")
            return [
                {"name": "personal", "mac": "one", "status": True},
                {"name": "legacy", "mac": "two", "status": False},
                {"name": "shared", "mac": "three", "status": True},
            ]

        def get_host_status(self, mac: str) -> bool:
            if mac == "one":
                raise TimeoutError
            return False

    monkeypatch.setattr(fritz, "FritzHosts", Router)
    monkeypatch.setenv("FRITZ_USERNAME", "fake")
    monkeypatch.setenv("FRITZ_PASSWORD", "fake")
    return polls


@pytest.mark.usefixtures("router_polls")
async def test_tracking_extra_people_preserves_the_automation_device_list() -> None:
    people = {"alex": {"devices": ["Personal"]}, "sam": {"devices": ["missing"]}}
    config = example(
        "circadia", {"presence": {"people": people, "devices": ["legacy"]}}
    )
    updates: asyncio.Queue[PersonPresence] = asyncio.Queue()
    observed: asyncio.Queue[PresenceEvent] = asyncio.Queue()
    watch = fritz.PhoneWatch(
        config.home.presence.devices,
        observed.put_nowait,
        SilentJournal(),
        profiles=Profiles(config, _clock(), updates.put_nowait),
    )
    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(watch.run())
        event = await observed.get()
        alex = await updates.get()
        sam = await updates.get()
        worker.cancel()
    assert event.home is False
    assert (alex.person, alex.home) == ("alex", True)
    assert (sam.person, sam.home) == ("sam", None)


async def test_profiles_reuse_automation_readings_when_all_names_are_covered(
    router_polls: list[str],
) -> None:
    people = {"alex": {"devices": ["LEGACY"]}}
    config = example("circadia", {"presence": {"people": people}})
    personal: asyncio.Queue[PersonPresence] = asyncio.Queue()
    observed: asyncio.Queue[PresenceEvent] = asyncio.Queue()
    watch = fritz.PhoneWatch(
        ("shared", "Legacy"),
        observed.put_nowait,
        SilentJournal(),
        profiles=Profiles(config, _clock(), personal.put_nowait),
    )
    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(watch.run())
        assert (await observed.get()).home is True
        assert (await personal.get()).home is False
        worker.cancel()
    assert router_polls == ["inventory"]


@pytest.mark.usefixtures("router_polls")
async def test_a_profile_timeout_does_not_cancel_automation_presence() -> None:
    people = {"alex": {"devices": ["personal"]}}
    config = example("circadia", {"presence": {"people": people}})
    personal: asyncio.Queue[PersonPresence] = asyncio.Queue()
    observed: asyncio.Queue[PresenceEvent] = asyncio.Queue()
    watch = fritz.PhoneWatch(
        ("shared",),
        observed.put_nowait,
        SilentJournal(),
        profiles=Profiles(config, _clock(), personal.put_nowait),
    )
    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(watch.run())
        assert (await observed.get()).home is True
        assert (await personal.get()).home is True
        watch.rebind(
            ("shared", "legacy"),
            profiles=Profiles(config, _clock(), personal.put_nowait),
        )
        assert (await observed.get()).home is None
        assert (await personal.get()).home is None
        assert (await observed.get()).home is False
        worker.cancel()


def _clock() -> VirtualClock:
    return VirtualClock(datetime(2026, 12, 26, tzinfo=UTC), ZoneInfo("UTC"))
