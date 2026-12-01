import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from circadia.adapters.router import Router
from circadia.config import load
from circadia.domain import SensorAvailabilityEvent, SensorReportEvent

CONFIG = Path("config/circadia.yaml")
PIR = "0x0000000000000001"


def devices(name: str) -> bytes:
    return json.dumps([{"friendly_name": name, "ieee_address": PIR}]).encode()


def test_discovery_after_availability_then_rename() -> None:
    router = Router(load(CONFIG))

    def decode(topic: str, data: bytes, retained: bool = False) -> list[tuple[str, object]]:
        return list(router.decode("zigbee2mqtt/" + topic, data, retained))

    assert decode("pir/availability", b'{"state":"online","extra":true}', True) == []
    assert decode("bridge/devices", devices("pir"), True) == [
        ("hallway", SensorAvailabilityEvent(PIR, True))
    ]
    sample = b'{"occupancy":true,"illuminance":60,"battery":83}'
    assert decode("pir", sample, True) == []
    assert decode("pir", sample) == [("hallway", SensorReportEvent(PIR, True, 60, 83))]
    assert decode("bridge/devices", devices("new/pir")) == [
        ("hallway", SensorAvailabilityEvent(PIR, False))
    ]
    assert decode("pir", sample) == []
    assert decode("new/pir", sample) == [("hallway", SensorReportEvent(PIR, True, 60, 83))]
    assert decode("new/pir/availability", b'{"state":"offline"}') == [
        ("hallway", SensorAvailabilityEvent(PIR, False))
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
