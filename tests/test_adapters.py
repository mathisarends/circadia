import json
from pathlib import Path

import pytest
from hueify.models import LightEvent
from pydantic import ValidationError

from circadia.adapters.common import encode
from circadia.adapters.hue import Expected
from circadia.adapters.zigbee import Router
from circadia.config import Config, load
from circadia.domain import Availability, Intent, IntentKind, Report, State

CONFIG = Path("config/circadia.yaml")
PIR = "0x0000000000000001"


def devices(name: str) -> bytes:
    return json.dumps([{"friendly_name": name, "ieee_address": PIR}]).encode()


def test_room_state_json_encodes_read_only_sensor_mappings() -> None:
    state = State(online=frozenset({PIR}), readings={PIR: True}, battery={PIR: 83.0})

    payload = json.loads(encode({"state": state, "battery": state.battery}))

    assert payload["state"]["online"] == [PIR]
    assert payload["state"]["readings"] == {PIR: True}
    assert payload["state"]["battery"] == {PIR: 83.0}
    assert payload["battery"] == {PIR: 83.0}


def test_discovery_after_availability_then_rename() -> None:
    router = Router(load(CONFIG))

    def decode(topic: str, data: bytes, retained: bool = False) -> list[tuple[str, object]]:
        return list(router.decode("zigbee2mqtt/" + topic, data, retained))

    assert decode("pir/availability", b'{"state":"online","extra":true}', True) == []
    assert decode("bridge/devices", devices("pir"), True) == [("hallway", Availability(PIR, True))]
    sample = b'{"occupancy":true,"illuminance":60,"battery":83}'
    assert decode("pir", sample, True) == []
    assert decode("pir", sample) == [("hallway", Report(PIR, True, 60, 83))]
    assert decode("bridge/devices", devices("new/pir")) == [("hallway", Availability(PIR, False))]
    assert decode("pir", sample) == []
    assert decode("new/pir", sample) == [("hallway", Report(PIR, True, 60, 83))]
    assert decode("new/pir/availability", b'{"state":"offline"}') == [
        ("hallway", Availability(PIR, False))
    ]


@pytest.mark.parametrize(
    "sample",
    [
        b'{"occupancy":"false"}',
        b'{"occupancy":null}',
        b'{"illuminance":NaN}',
        b'{"battery":101}',
        b"[]",
        b"not json",
    ],
)
def test_malformed_device_payload(sample: bytes) -> None:
    router = Router(load(CONFIG))
    router.decode("zigbee2mqtt/bridge/devices", devices("pir"))
    with pytest.raises(ValueError):
        router.decode("zigbee2mqtt/pir", sample)


@pytest.mark.parametrize("data", [b"{}", b'"online"', b'{"state":"unknown"}'])
def test_bridge_and_sensor_status_require_known_state(data: bytes) -> None:
    router = Router(load(CONFIG))
    with pytest.raises(ValidationError):
        router.decode("zigbee2mqtt/bridge/state", data)
    with pytest.raises(ValidationError):
        router.decode("zigbee2mqtt/pir/availability", data)


def test_nonretained_intent_and_schema() -> None:
    router = Router(load(CONFIG))
    topic = "circadia/rooms/hallway/intent"
    msg = b'{"action":"scene","scene":"day"}'
    events = router.decode(topic, msg)
    assert events == [("hallway", Intent(IntentKind.SCENE, "day"))]
    _, event = events[0]
    assert isinstance(event, Intent)
    assert event.kind is IntentKind.SCENE
    assert json.loads(encode(event)) == {"kind": "scene", "scene": "day"}
    assert router.decode(topic, msg, True) == []
    assert router.decode("circadia/rooms/intent", msg) == []
    assert router.decode("circadia/rooms/hallway/extra/intent", msg) == []
    with pytest.raises(ValueError, match="Unknown scene"):
        router.decode(topic, msg.replace(b"day", b"dawn"))
    with pytest.raises(ValidationError):
        router.decode(topic, b'{"action":"unknown"}')


@pytest.mark.parametrize("data", [{"brightness": 84.8}, {"brightness": 10}])
def test_hue_echo_matches_partial_updates(data: dict[str, float]) -> None:
    config = load(CONFIG)
    change = LightEvent.model_validate(
        {"type": "light", "id": str(config.rooms["hallway"].light), "dimming": data}
    )
    assert Expected(config.scenes["day"], float("inf")).matches(change) == (
        data["brightness"] == 84.8
    )
    assert not Expected(config.scenes["day"], 0).matches(change)


@pytest.mark.parametrize(
    "section,value",
    [
        ("timezone", "invalid/zone"),
        ("schedule", {"20:00": "missing"}),
        ("defaults", {"timeout": -1}),
        ("rooms", {}),
        ("unknown", {}),
    ],
)
def test_bad_config(section: str, value: object) -> None:
    data = load(CONFIG).model_dump()
    data[section] = value
    with pytest.raises(ValidationError):
        Config.model_validate(data)
