import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from circadia.adapters.encoding import encode
from circadia.adapters.router import Router
from circadia.config import load
from circadia.domain import (
    EventKind,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    SceneRequestedEvent,
)

CONFIG = Path("config/circadia.yaml")


def test_nonretained_intent_and_schema() -> None:
    router = Router(load(CONFIG))
    topic = "circadia/rooms/hallway/intent"
    msg = b'{"action":"scene","scene":"day"}'
    events = router.decode(topic, msg)
    assert events == [("hallway", SceneRequestedEvent("day"))]
    _, event = events[0]
    assert event.kind is EventKind.SCENE_REQUESTED
    assert json.loads(encode(event)) == {"kind": "scene_requested", "scene": "day"}
    assert router.decode(topic, b'{"action":"set_override"}') == [
        ("hallway", PauseAutomaticScenesEvent())
    ]
    assert router.decode(topic, b'{"action":"clear_override"}') == [
        ("hallway", ResumeAutomaticScenesEvent())
    ]
    assert router.decode(topic, msg, True) == []
    assert router.decode("circadia/rooms/intent", msg) == []
    assert router.decode("circadia/rooms/hallway/extra/intent", msg) == []
    with pytest.raises(ValueError, match="Unknown scene"):
        router.decode(topic, msg.replace(b"day", b"dawn"))
    with pytest.raises(ValidationError):
        router.decode(topic, b'{"action":"unknown"}')
    with pytest.raises(ValueError, match="Unexpected scene"):
        router.decode(topic, b'{"action":"set_override","scene":"day"}')
