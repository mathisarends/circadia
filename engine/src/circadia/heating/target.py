from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from circadia.heating.policy import Policy
from circadia.heating.state import State
from circadia.heating.window import AIRING_TEMPERATURE


class Reason(StrEnum):
    AIRING = "airing"
    SCHEDULE = "schedule"
    AWAY = "away"
    EARLY = "early"
    MANUAL = "manual"
    OVERRIDE = "override"


@dataclass(frozen=True, slots=True)
class Target:
    temperature: float
    reason: Reason


def target_at(policy: Policy, state: State, local: datetime) -> Target:
    target = _normal_target(policy, state, local)
    if policy.window_detection and state.airing:
        return Target(min(target.temperature, AIRING_TEMPERATURE), Reason.AIRING)
    return target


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


def _normal_target(policy: Policy, state: State, local: datetime) -> Target:
    if state.hold is not None:
        reason = Reason.OVERRIDE if state.hold.remote else Reason.MANUAL
        return Target(state.hold.temperature, reason)
    return automatic_target(policy, state, local)
