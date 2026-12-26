from enum import StrEnum


class MqttTopic(StrEnum):
    ROOM_PREFIX = "circadia/rooms/"
    INTENT_SUFFIX = "/intent"
    STATE_SUFFIX = "/state"
    ROOM_INTENT_FILTER = f"{ROOM_PREFIX}+{INTENT_SUFFIX}"
    STATUS = "circadia/status"
    EVENTS = "circadia/events"
    SPEAKER = "circadia/observations/speaker"
