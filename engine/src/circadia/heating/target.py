from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from circadia.heating.policy import Policy
from circadia.heating.state import State


class Reason(StrEnum):
    SCHEDULE = "schedule"
    AWAY = "away"
    EARLY = "early"
    MANUAL = "manual"


@dataclass(frozen=True, slots=True)
class Target:
    temperature: float
    reason: Reason


def target_at(policy: Policy, state: State, local: datetime) -> Target:
    if state.hold is not None:
        return Target(state.hold.temperature, Reason.MANUAL)
    return automatic_target(policy, state, local)


def automatic_target(policy: Policy, state: State, local: datetime) -> Target:
    scheduled = policy.temperature_at(local)
    if (
        state.away
        and policy.away_temperature is not None
        and policy.away_temperature < scheduled
    ):
        return Target(policy.away_temperature, Reason.AWAY)
    if state.early is not None:
        return Target(state.early.temperature, Reason.EARLY)
    return Target(scheduled, Reason.SCHEDULE)
