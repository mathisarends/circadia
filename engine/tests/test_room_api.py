import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from circadia.adapters.encoding import encode
from circadia.adapters.room_api import RequestDecoder
from circadia.config import load
from circadia.domain import (
    ContextEvent,
    Event,
    EventKind,
    ModeEvent,
    OffRequestedEvent,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    SceneRequestedEvent,
)

CONFIG = Path("config/circadia.yml")


def test_nonretained_intent_and_schema() -> None:
    requests = RequestDecoder(load(CONFIG))
    topic = "circadia/rooms/hallway/intent"
    msg = b'{"action":"scene","scene":"bright"}'
    events = requests.decode(topic, msg)
    assert events == [("hallway", SceneRequestedEvent("bright"))]
    _, event = events[0]
    assert event.kind is EventKind.SCENE_REQUESTED
    assert json.loads(encode(event)) == {"kind": "scene_requested", "scene": "bright"}
    assert requests.decode(topic, b'{"action":"set_override"}') == [
        ("hallway", PauseAutomaticScenesEvent())
    ]
    assert requests.decode(topic, b'{"action":"clear_override"}') == [
        ("hallway", ResumeAutomaticScenesEvent())
    ]
    assert requests.decode(topic, msg, retained=True) == []
    assert requests.decode("circadia/rooms/intent", msg) == []
    assert requests.decode("circadia/rooms/hallway/extra/intent", msg) == []
    with pytest.raises(ValueError, match="Unknown scene"):
        requests.decode(topic, msg.replace(b"bright", b"dawn"))
    with pytest.raises(ValidationError):
        requests.decode(topic, b'{"action":"unknown"}')
    with pytest.raises(ValueError, match="Unexpected scene"):
        requests.decode(topic, b'{"action":"set_override","scene":"bright"}')


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b'{"action":"scene","scene":"dim"}', SceneRequestedEvent("dim")),
        (b'{"action":"off"}', OffRequestedEvent()),
        (b'{"action":"set_override"}', PauseAutomaticScenesEvent()),
        (b'{"action":"clear_override"}', ResumeAutomaticScenesEvent()),
        (b'{"action":"mode","mode":null}', ModeEvent(None)),
    ],
)
def test_room_intents_decode_to_events(payload: bytes, expected: Event) -> None:
    topic = "circadia/rooms/study/intent"
    decoder = RequestDecoder(load(CONFIG))
    assert decoder.decode(topic, payload) == [("study", expected)]
    with_correlation_id = json.dumps(
        {**json.loads(payload), "correlation_id": "screen-42"}
    )
    assert decoder.decode(topic, with_correlation_id.encode()) == [("study", expected)]


def test_a_context_request_may_carry_a_correlation_id() -> None:
    decoder = RequestDecoder(load(Path("config/adaptive.yml")))
    payload = b'{"action":"context","source":"tv","state":"playing","correlation_id":"screen-42"}'
    decoded = decoder.decode("circadia/rooms/studio/intent", payload, received_at=5)
    assert decoded == [("studio", ContextEvent("tv", "playing", 5))]
