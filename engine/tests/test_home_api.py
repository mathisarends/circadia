import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import aiomqtt
import pytest
from homes import example

from circadia.adapters.feed import Feed
from circadia.adapters.heating_api import HeatingApi
from circadia.adapters.home_api import HomeApi
from circadia.adapters.offline import VirtualClock
from circadia.adapters.timeline import PersonPresence, Profiles

START = datetime(2026, 12, 12, 12, tzinfo=UTC)
STUDIO = "circadia/v1/rooms/studio/"
PERSON = "circadia/v1/people/p1/home"


async def test_personal_automation_is_private_until_explicitly_shared() -> None:
    clock = VirtualClock(START, ZoneInfo("UTC"))
    broker = AsyncMock(spec=aiomqtt.Client)
    home = HomeApi(clock)
    people = {"p1": {"devices": ["MyPhone", "Tablet"]}, "p2": {}}
    presence = {"people": people, "devices": ["Guest"]}
    config = example("adaptive", {"presence": presence})
    home.rebind(config)
    home.report_home(home=False)
    home.report_person(PersonPresence(person="p1", home=True))
    await home.feed.connect(broker)
    retained = {
        call.args[0]: json.loads(call.args[1])
        for call in broker.publish.await_args_list
    }
    assert retained["circadia/v1/home/state"]["state"] == "away"
    assert not any("/people/" in topic for topic in retained)
    shared = example("adaptive", {"presence": presence | {"publish_people": True}})
    home.rebind(shared)
    profiles = Profiles(shared, clock)
    profiles.live = home.report_person
    profiles.observe({"myphone": True, "tablet": None})
    broker.reset_mock()
    await home.feed.flush(broker)
    retained = {
        call.args[0]: json.loads(call.args[1])
        for call in broker.publish.await_args_list
    }
    assert retained[PERSON]["state"] == "home"
    assert retained["circadia/v1/people/p2/home"]["state"] == "unknown"
    assert "circadia/v1/home/state" not in retained
    home.rebind(config)
    await home.feed.flush(broker)
    broker.publish.assert_any_await(PERSON, "", qos=1, retain=True)


async def test_renew_presence_between_history_entries() -> None:
    clock = VirtualClock(START, ZoneInfo("UTC"))
    broker = AsyncMock(spec=aiomqtt.Client)
    home = HomeApi(clock)
    config = example(
        "adaptive",
        {
            "presence": {
                "people": {"p1": {"devices": ["Phone"]}},
                "publish_people": True,
                "away_after": "1m",
            }
        },
    )
    home.rebind(config)
    history: list[PersonPresence] = []
    profiles = Profiles(config, clock, history.append)
    profiles.live = home.report_person
    profiles.observe({"phone": True})
    await home.feed.connect(broker)
    broker.reset_mock()
    clock.seconds = 30
    profiles.observe({"phone": False})
    await home.feed.flush(broker)
    [update] = broker.publish.await_args_list
    assert update.args[0] == PERSON
    reading = json.loads(update.args[1])
    assert reading["state"] == "home"
    assert datetime.fromisoformat(reading["valid_until"]) == START + timedelta(
        seconds=120
    )
    assert [entry.home for entry in history] == [True]
    clock.seconds = 90
    profiles.observe({"phone": False})
    await home.feed.flush(broker)
    assert json.loads(broker.publish.await_args_list[-1].args[1])["state"] == "away"
    assert [entry.home for entry in history] == [True, False]


async def test_reconnect_republishes_snapshots_and_deletes_removed_entries() -> None:
    broker = AsyncMock(spec=aiomqtt.Client)
    clock = VirtualClock(START, ZoneInfo("UTC"))
    home = HomeApi(clock)
    feed = home.feed
    initial = example(
        "adaptive",
        {
            "presence": {
                "publish_people": True,
                "people": {"p1": {"devices": ["Desk phone", "Spare"]}},
            },
            "rooms/studio/heating": {"schedule": {"06:00": 21}},
        },
    )
    home.rebind(initial)
    profiles = Profiles(initial, clock)
    profiles.live = home.report_person
    profiles.observe({"desk phone": False, "spare": None})
    await feed.connect(broker)
    retained = {
        call.args[0]: json.loads(call.args[1])
        for call in broker.publish.await_args_list
    }
    assert retained[PERSON]["state"] == "unknown"
    assert retained["circadia/v1/home/state"]["state"] == "unknown"
    assert retained[STUDIO + "heating/state"]["target_temperature"] == 21
    caps = retained[STUDIO + "capabilities"]
    assert caps["heating"] and caps["lighting"] and "movie" in caps["modes"]
    assert caps["contexts"]["tv"]["states"]["playing"] == "movie"
    assert caps["contexts"]["tv"]["ttl_seconds"] == 30
    assert "0x0000" not in json.dumps(retained)
    assert "Desk phone" not in json.dumps(retained)

    feed.disconnect()
    broker.reset_mock()
    updated = example("circadia")
    home.rebind(updated)
    await feed.connect(broker)
    for topic in (PERSON, STUDIO + "capabilities", STUDIO + "heating/state"):
        broker.publish.assert_any_await(topic, "", qos=1, retain=True)
    assert any(
        call.args[0].endswith("study/capabilities")
        for call in broker.publish.await_args_list
    )


async def test_unacknowledged_deletions_survive_a_broker_failure() -> None:
    broker = AsyncMock(spec=aiomqtt.Client)
    feed = Feed()
    await feed.connect(broker)
    feed.reconcile(PERSON)
    broker.publish.side_effect = aiomqtt.MqttError("lost connection")
    with pytest.raises(aiomqtt.MqttError):
        await feed.flush(broker)
    feed.disconnect()
    broker.reset_mock()
    broker.publish.side_effect = None
    await feed.connect(broker)
    broker.publish.assert_awaited_once_with(PERSON, "", qos=1, retain=True)
    feed.disconnect()
    broker.reset_mock()
    await feed.connect(broker)
    broker.publish.assert_not_awaited()


async def test_activity_uses_sensor_time_and_does_not_replay() -> None:
    clock = VirtualClock(START, ZoneInfo("UTC"))
    broker = AsyncMock(spec=aiomqtt.Client)
    home = HomeApi(clock)
    feed = home.feed
    config = example(
        "adaptive",
        {
            "rooms/studio/spots": ["couch"],
            "rooms/studio/sensors/sofa/spot": "couch",
        },
    )
    address = config.rooms["studio"].settings.sensors["sofa"].zigbee
    home.rebind(config)
    await feed.connect(broker)
    broker.reset_mock()
    home.activity.report(address, START - timedelta(minutes=1), active=True)
    home.activity.report(address, START - timedelta(seconds=2), active=False)
    home.activity.report(address, START, active=False)
    await feed.flush(broker)
    assert broker.publish.await_count == 1
    sent = broker.publish.await_args_list[0]
    assert sent.args[0] == STUDIO + "activity" and not sent.kwargs["retain"]
    event = json.loads(sent.args[1])
    assert event["area"] == "couch" and event["active"] is False
    assert datetime.fromisoformat(event["observed_at"]) == START - timedelta(seconds=2)
    home.activity.report(address, START, active=True)
    feed.disconnect()
    home.activity.disconnect()
    broker.reset_mock()
    await feed.connect(broker)
    assert {call.args[0] for call in broker.publish.await_args_list} == {
        "circadia/v1/home/state",
        STUDIO + "capabilities",
    }


@pytest.mark.parametrize(
    "invalid",
    [
        pytest.param({"temperature": 31}, id="above-maximum"),
        pytest.param({"temperature": 4.5}, id="below-minimum"),
        pytest.param({"temperature": 19.3}, id="wrong-step"),
        pytest.param({"temperature": "19"}, id="string-number"),
        pytest.param({"duration": 30}, id="missing-unit"),
        pytest.param({"duration": "0s"}, id="zero"),
        pytest.param({"duration": "25h"}, id="over-one-day"),
        pytest.param({"unknown": True}, id="extra-key"),
        pytest.param({"action": "clear_override"}, id="clear-with-temperature"),
        pytest.param({"action": "invalid"}, id="unknown-action"),
    ],
)
def test_reject_invalid_thermal_requests(invalid: dict[str, object]) -> None:
    clock = VirtualClock(START, ZoneInfo("UTC"))
    heat = HeatingApi(Feed(), clock, control=True)
    config = example("adaptive", {"rooms/studio/heating": {"schedule": {"06:00": 21}}})
    heat.rebind(config)
    request = {"action": "set_temperature", "duration": "1h", "temperature": 22}
    with pytest.raises(ValueError):
        heat.request(STUDIO + "heating/intent", json.dumps(request | invalid).encode())
    with pytest.raises(ValueError, match="No heating"):
        heat.request(
            "circadia/v1/rooms/missing/heating/intent", json.dumps(request).encode()
        )
