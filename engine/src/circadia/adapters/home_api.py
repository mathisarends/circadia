from datetime import UTC, datetime, timedelta

from circadia.adapters.activity import Activity
from circadia.adapters.encoding import encode
from circadia.adapters.feed import Feed
from circadia.adapters.heating_api import HeatingApi
from circadia.adapters.timeline import PersonPresence
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock
from circadia.config import Config

_STATUS = {True: "home", False: "away", None: "unknown"}
_VALIDITY = timedelta(seconds=90)


class HomeApi:
    def __init__(self, clock: Clock, *, control_heating: bool = False) -> None:
        self.feed = Feed()
        self.activity = Activity(self.feed, clock)
        self.heating = HeatingApi(self.feed, clock, control=control_heating)
        self._clock = clock
        self._rooms: set[str] = set()
        self._people: dict[str, tuple[str, ...]] = {}
        self._phones: tuple[str, ...] | None = None

    def rebind(self, config: Config) -> None:
        rooms = set(config.home.rooms)
        for room in self._rooms - rooms:
            self.feed.remove(_capabilities_topic(room))
        for room in config.home.rooms:
            self.feed.retain(_capabilities_topic(room), _capabilities(config, room))
        self._rooms = rooms
        self.activity.rebind(config)
        self.heating.rebind(config)
        presence = config.home.presence
        people = {}
        if presence.publish_people:
            people = {key: person.devices for key, person in presence.people.items()}
        for key in self._people.keys() - people.keys():
            self.feed.remove(_person_topic(key))
        for key, names in people.items():
            if self._people.get(key) != names:
                self.feed.retain(
                    _person_topic(key), _presence(self._clock.local(), home=None)
                )
        self._people = people
        if self._phones != presence.devices:
            self._phones = presence.devices
            self.report_home(home=None)

    def report_home(self, *, home: bool | None) -> None:
        self.feed.retain(MqttTopic.HOME, _presence(self._clock.local(), home=home))

    def report_person(self, reading: PersonPresence) -> None:
        if reading.person in self._people:
            self.feed.retain(
                _person_topic(reading.person),
                _presence(self._clock.local(), home=reading.home),
            )

    def receive(self, topic: str, payload: bytes, *, retained: bool) -> None:
        if topic.endswith(MqttTopic.HEATING_INTENT):
            if not retained:
                self.heating.request(topic, payload)
        elif retained and payload:
            self.feed.reconcile(topic)


def _presence(observed: datetime, *, home: bool | None) -> str:
    now = observed.astimezone(UTC)
    return encode(
        {
            "state": _STATUS[home],
            "source": "wifi",
            "observed_at": now.isoformat(),
            "valid_until": (now + _VALIDITY).isoformat(),
        }
    )


def _person_topic(key: str) -> str:
    return f"{MqttTopic.PEOPLE}{key}/home"


def _capabilities_topic(room: str) -> str:
    return f"{MqttTopic.ROOMS}{room}/capabilities"


def _capabilities(config: Config, room: str) -> str:
    original = config.home.rooms[room]
    lights = config.rooms.get(room)
    contexts = {}
    if lights:
        for name, source in lights.settings.contexts.items():
            contexts[name] = {
                "states": source.states,
                "ttl_seconds": source.ttl,
                "debounce_seconds": source.debounce,
                "priority": source.priority,
            }
    sensors = {
        alias: {"type": sensor.detects, "area": sensor.spot}
        for alias, sensor in original.sensors.items()
        if sensor.activity
    }
    return encode(
        {
            "name": original.name or room,
            "lighting": lights is not None,
            "heating": room in config.heating,
            "scenes": sorted(lights.scenes) if lights else [],
            "modes": sorted(lights.settings.modes) if lights else [],
            "contexts": contexts,
            "areas": list(original.spots),
            "sensors": sensors,
        }
    )
