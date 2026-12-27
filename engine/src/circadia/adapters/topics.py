from enum import StrEnum


class MqttTopic(StrEnum):
    ROOM_PREFIX = "circadia/rooms/"
    INTENT_SUFFIX = "/intent"
    STATE_SUFFIX = "/state"
    ROOM_INTENT_FILTER = f"{ROOM_PREFIX}+{INTENT_SUFFIX}"
    STATUS = "circadia/status"
    SYNC = "circadia/v1/sync"
    EVENTS = "circadia/events"
    SPEAKER = "circadia/observations/speaker"
    HOME = "circadia/v1/home/state"
    PEOPLE = "circadia/v1/people/"
    ROOMS = "circadia/v1/rooms/"
    HEATING_INTENT = "/heating/intent"
    HEATING_FILTER = f"{ROOMS}+{HEATING_INTENT}"
    PEOPLE_FILTER = f"{PEOPLE}+/home"
    CAPABILITIES_FILTER = f"{ROOMS}+/capabilities"
    HEATING_STATE_FILTER = f"{ROOMS}+/heating/state"
