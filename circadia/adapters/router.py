from circadia.adapters.room_api import RequestDecoder
from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import ZigbeeDecoder
from circadia.application import Delivery
from circadia.config import Config


class Router:
    """Hand each MQTT message to the decoder that understands its topic."""

    def __init__(self, config: Config) -> None:
        self._requests = RequestDecoder(config)
        self._zigbee = ZigbeeDecoder(config)

    def decode(self, topic: str, data: bytes, retained: bool = False) -> list[Delivery]:
        if topic.startswith(MqttTopic.ROOM_PREFIX):
            return self._requests.decode(topic, data, retained)
        return self._zigbee.decode(topic, data, retained)
