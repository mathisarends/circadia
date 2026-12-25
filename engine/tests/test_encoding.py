import json

from circadia.adapters.encoding import encode
from circadia.domain import State

PIR = "0x0000000000000001"


def test_room_state_json_encodes_read_only_sensor_mappings() -> None:
    state = State(
        online_sensors=frozenset({PIR}), readings={PIR: True}, battery={PIR: 83.0}
    )

    payload = json.loads(encode({"state": state, "battery": state.battery}))

    assert payload["state"]["online_sensors"] == [PIR]
    assert payload["state"]["readings"] == {PIR: True}
    assert payload["state"]["battery"] == {PIR: 83.0}
    assert payload["battery"] == {PIR: 83.0}
