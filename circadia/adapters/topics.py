from enum import StrEnum


class MqttTopic(StrEnum):
    """Canonical MQTT topics, path fragments and subscription filters."""

    ZIGBEE_PREFIX = "zigbee2mqtt/"
    BRIDGE_PREFIX = f"{ZIGBEE_PREFIX}bridge/"
    BRIDGE_STATE = f"{BRIDGE_PREFIX}state"
    AVAILABILITY_SUFFIX = "/availability"

    ROOM_PREFIX = "circadia/rooms/"
    INTENT_SUFFIX = "/intent"
    STATE_SUFFIX = "/state"
    ROOM_INTENT_FILTER = f"{ROOM_PREFIX}+{INTENT_SUFFIX}"
    STATUS = "circadia/status"
