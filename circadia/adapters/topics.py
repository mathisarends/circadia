from enum import StrEnum


class MqttTopic(StrEnum):
    """Canonical MQTT topics, path fragments and subscription filters."""

    ZIGBEE_PREFIX = "zigbee2mqtt/"
    BRIDGE_DEVICES = f"{ZIGBEE_PREFIX}bridge/devices"
    BRIDGE_STATE = f"{ZIGBEE_PREFIX}bridge/state"
    ZIGBEE_FILTER = f"{ZIGBEE_PREFIX}#"
    AVAILABILITY_SUFFIX = "/availability"

    ROOM_PREFIX = "circadia/rooms/"
    INTENT_SUFFIX = "/intent"
    STATE_SUFFIX = "/state"
    ROOM_INTENT_FILTER = f"{ROOM_PREFIX}+{INTENT_SUFFIX}"
    STATUS = "circadia/status"
