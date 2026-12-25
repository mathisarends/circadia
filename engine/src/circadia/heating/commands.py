from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SetTemperature:
    temperature: float
    thermostats: frozenset[str]


@dataclass(frozen=True, slots=True)
class AskThermostats:
    thermostats: frozenset[str]


type HeatingCommand = SetTemperature | AskThermostats
