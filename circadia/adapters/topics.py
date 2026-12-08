from enum import StrEnum


class MqttTopic(StrEnum):
    """Canonical MQTT topics, path fragments and subscription filters."""

    ROOM_PREFIX = "circadia/rooms/"
    INTENT_SUFFIX = "/intent"
    STATE_SUFFIX = "/state"
    ROOM_INTENT_FILTER = f"{ROOM_PREFIX}+{INTENT_SUFFIX}"
    STATUS = "circadia/status"
