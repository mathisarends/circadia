from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from circadia.heating import (
    AskThermostats,
    BridgeAvailabilityEvent,
    Event,
    HeatingCommand,
    OverrideEvent,
    Policy,
    PresenceEvent,
    Reason,
    SetTemperature,
    State,
    Target,
    ThermostatAvailabilityEvent,
    ThermostatReportEvent,
    TickEvent,
    decide,
    target_at,
)

BERLIN = ZoneInfo("Europe/Berlin")
WINDOW, SOFA = "window", "sofa"
BOTH = frozenset({WINDOW, SOFA})
POLICY = Policy(
    thermostats=BOTH,
    schedule=((time(6, 30), 20), (time(17), 22), (time(22, 30), 18)),
    away_temperature=17,
    away_after_seconds=1200,
    manual_seconds=7200,
    lower_early_seconds=3600,
)
MINUTE = 60
HOUR = 3600


@dataclass
class Room:
    start: datetime
    policy: Policy = POLICY
    state: State = field(default_factory=State)
    seconds: float = 0

    def send(self, event: Event) -> HeatingCommand | None:
        self.state, command = decide(
            self.policy, self.state, event, self.seconds, self.local
        )
        return command

    def after(self, seconds: float) -> HeatingCommand | None:
        self.seconds += seconds
        return self.send(TickEvent())

    def report(self, thermostat: str, temperature: float) -> HeatingCommand | None:
        return self.send(ThermostatReportEvent(thermostat, temperature))

    def confirm(self, command: HeatingCommand | None) -> None:
        assert isinstance(command, SetTemperature)
        for thermostat in command.thermostats:
            assert self.report(thermostat, command.temperature) is None

    @property
    def local(self) -> datetime:
        return self.start + timedelta(seconds=self.seconds)

    @property
    def target(self) -> Target:
        return target_at(self.policy, self.state, self.local)


def heated(at: str) -> Room:
    room = Room(datetime.fromisoformat(f"2026-12-12T{at}").replace(tzinfo=BERLIN))
    room.send(PresenceEvent(home=True))
    room.send(BridgeAvailabilityEvent(online=True))
    temperature = POLICY.temperature_at(room.local)
    for thermostat in (WINDOW, SOFA):
        room.report(thermostat, temperature)
    assert room.after(0) is None
    return room


def test_temporary_temperature_expires_into_the_current_schedule() -> None:
    room = heated("16:59")
    command = room.send(OverrideEvent(21.5, 2 * MINUTE))
    assert command == SetTemperature(21.5, BOTH)
    room.confirm(command)
    assert room.after(MINUTE) is None
    assert room.target == Target(21.5, Reason.OVERRIDE)
    assert room.after(MINUTE) == SetTemperature(22, BOTH)
    assert room.target == Target(22, Reason.SCHEDULE)
    assert room.send(OverrideEvent(23, MINUTE)) is None
    assert room.target == Target(22, Reason.SCHEDULE)


def test_local_choice_replaces_remote_request_and_survives_remote_release() -> None:
    room = heated("12:00")
    room.confirm(room.send(OverrideEvent(21, HOUR)))
    assert room.report(WINDOW, 23) is None
    room.send(OverrideEvent(19, HOUR))
    room.send(OverrideEvent(None, 0))
    assert room.target == Target(23, Reason.MANUAL)
    assert room.after(10) == SetTemperature(23, frozenset({SOFA}))


def test_airing_limits_a_remote_request_until_the_room_recovers() -> None:
    room = heated("12:00")
    room.policy = replace(POLICY, window_detection=True)
    room.send(ThermostatReportEvent(WINDOW, local_temperature=22))
    room.after(MINUTE)
    room.confirm(room.send(ThermostatReportEvent(WINDOW, local_temperature=19)))
    assert room.send(OverrideEvent(23, HOUR)) is None
    assert room.target == Target(12, Reason.AIRING)
    assert room.send(
        ThermostatReportEvent(WINDOW, local_temperature=21)
    ) == SetTemperature(23, BOTH)
    assert room.target == Target(23, Reason.OVERRIDE)


def test_leaving_ends_a_remote_heating_request() -> None:
    room = heated("12:00")
    room.confirm(room.send(OverrideEvent(21, HOUR)))
    room.send(PresenceEvent(home=False))
    assert room.after(POLICY.away_after_seconds) == SetTemperature(17, BOTH)
    assert room.target == Target(17, Reason.AWAY)


def test_the_last_entry_of_the_day_carries_on_across_midnight() -> None:
    assert POLICY.temperature_at(datetime(2026, 12, 12, 3, tzinfo=BERLIN)) == 18
    assert POLICY.temperature_at(datetime(2026, 12, 12, 6, 30, tzinfo=BERLIN)) == 20
    assert POLICY.temperature_at(datetime(2026, 12, 12, 23, tzinfo=BERLIN)) == 18


def test_draught_and_recovery_follow_current_schedule_without_contact() -> None:
    room = heated("22:28")
    room.policy = replace(POLICY, window_detection=True)
    room.send(ThermostatReportEvent(WINDOW, local_temperature=22))
    room.after(60)
    room.confirm(room.send(ThermostatReportEvent(WINDOW, local_temperature=19)))
    assert room.target == Target(12, Reason.AIRING)
    assert room.after(120) is None
    assert room.send(ThermostatReportEvent(SOFA, local_temperature=23)) is None
    assert room.send(
        ThermostatReportEvent(WINDOW, local_temperature=21)
    ) == SetTemperature(18, BOTH)
    assert room.target == Target(18, Reason.SCHEDULE)


def test_draught_times_out_without_turning_on_a_disabled_valve() -> None:
    room = heated("15:00")
    room.policy = replace(POLICY, window_detection=True)
    room.send(ThermostatReportEvent(SOFA, switched_off=True))
    room.send(ThermostatReportEvent(WINDOW, local_temperature=23))
    room.after(271)
    assert room.send(ThermostatReportEvent(WINDOW, local_temperature=20)) is None
    room.after(30)
    room.confirm(room.send(ThermostatReportEvent(WINDOW, local_temperature=18)))
    assert room.after(1799) is None
    assert room.after(1) == SetTemperature(20, frozenset({WINDOW}))


def test_the_schedule_moves_every_thermostat_of_the_room() -> None:
    room = heated("16:59")
    command = room.after(MINUTE)
    assert command == SetTemperature(22, BOTH)
    room.confirm(command)
    assert room.after(MINUTE) is None


def test_a_start_asks_first_and_leaves_matching_thermostats_alone() -> None:
    room = Room(datetime(2026, 12, 12, 12, tzinfo=BERLIN))
    assert room.send(BridgeAvailabilityEvent(online=True)) == AskThermostats(BOTH)
    assert room.report(WINDOW, 20) is None
    assert room.after(29) is None
    assert room.after(1) == SetTemperature(20, frozenset({SOFA}))


def test_the_first_report_is_not_a_manual_change() -> None:
    room = Room(datetime(2026, 12, 12, 12, tzinfo=BERLIN))
    room.send(BridgeAvailabilityEvent(online=True))
    assert room.report(WINDOW, 25) == SetTemperature(20, frozenset({WINDOW}))
    assert room.target.reason is Reason.SCHEDULE


def test_nothing_is_sent_while_the_bridge_is_offline() -> None:
    room = heated("16:59")
    assert room.send(BridgeAvailabilityEvent(online=False)) is None
    assert room.after(HOUR) is None
    assert room.send(BridgeAvailabilityEvent(online=True)) == AskThermostats(BOTH)
    assert room.after(1) == SetTemperature(22, BOTH)


def test_a_bridge_that_repeats_itself_only_asks_unknown_thermostats() -> None:
    room = heated("12:00")
    assert room.send(BridgeAvailabilityEvent(online=True)) is None


def test_an_unconfirmed_temperature_is_repeated_less_and_less_often() -> None:
    room = heated("16:59")
    assert room.after(MINUTE) == SetTemperature(22, BOTH)
    room.report(WINDOW, 22)
    pauses = []
    waited = 0
    for _ in range(3 * HOUR // 10):
        waited += 10
        if room.after(10) is not None:
            pauses.append(waited)
            waited = 0
    assert pauses[:7] == [60, 120, 240, 480, 960, 1800, 1800]


def test_an_offline_thermostat_catches_up_when_it_returns() -> None:
    room = heated("16:59")
    room.send(ThermostatAvailabilityEvent(SOFA, online=False))
    assert room.after(MINUTE) == SetTemperature(22, frozenset({WINDOW}))
    returned = room.send(ThermostatAvailabilityEvent(SOFA, online=True))
    assert returned == SetTemperature(22, frozenset({SOFA}))


def test_a_message_from_before_the_command_is_not_a_manual_change() -> None:
    room = heated("16:59")
    room.after(MINUTE)
    assert room.report(WINDOW, 20) is None
    assert room.report(WINDOW, 22) is None
    assert room.target == Target(22, Reason.SCHEDULE)


def test_late_confirmations_of_replaced_commands_are_not_manual_changes() -> None:
    room = heated("08:00")
    room.send(PresenceEvent(home=False))
    assert room.after(20 * MINUTE) == SetTemperature(17, BOTH)
    assert room.send(PresenceEvent(home=True)) == SetTemperature(20, BOTH)
    for temperature in (20, 17, 20):
        assert room.report(WINDOW, temperature) is None
    assert room.target == Target(20, Reason.SCHEDULE)
    assert room.after(MINUTE) == SetTemperature(20, frozenset({SOFA}))
    assert room.report(SOFA, 20) is None
    assert room.after(HOUR) is None


def test_turning_one_thermostat_moves_the_others_once_the_hand_is_off() -> None:
    room = heated("18:00")
    assert room.report(SOFA, 22.5) is None
    assert room.after(5) is None
    assert room.report(SOFA, 23) is None
    assert room.after(9) is None
    assert room.after(1) == SetTemperature(23, frozenset({WINDOW}))
    assert room.target == Target(23, Reason.MANUAL)


def test_a_manual_change_ends_after_its_time_and_the_schedule_takes_over() -> None:
    room = heated("21:00")
    room.report(SOFA, 23)
    room.confirm(room.after(10))
    assert room.after(90 * MINUTE) is None
    assert room.target.temperature == 23
    assert room.after(30 * MINUTE) == SetTemperature(18, BOTH)
    assert room.target.reason is Reason.SCHEDULE


def test_turning_back_to_the_plan_ends_a_manual_change() -> None:
    room = heated("18:00")
    room.report(SOFA, 25)
    room.confirm(room.after(10))
    assert room.report(SOFA, 22) == SetTemperature(22, frozenset({WINDOW}))
    assert room.target.reason is Reason.SCHEDULE


def test_a_manual_change_beats_a_command_that_is_still_on_its_way() -> None:
    room = heated("16:59")
    room.after(MINUTE)
    room.report(WINDOW, 24)
    assert room.report(WINDOW, 22) is None
    assert room.after(10) == SetTemperature(24, BOTH)


def test_a_short_errand_changes_nothing() -> None:
    room = heated("08:00")
    room.send(PresenceEvent(home=False))
    assert room.after(19 * MINUTE) is None
    room.send(PresenceEvent(home=True))
    assert room.after(HOUR) is None
    assert room.target == Target(20, Reason.SCHEDULE)


def test_repeated_absence_does_not_restart_the_countdown() -> None:
    room = heated("08:00")
    room.send(PresenceEvent(home=False))
    room.after(15 * MINUTE)
    room.send(PresenceEvent(home=False))
    assert room.after(5 * MINUTE) == SetTemperature(17, BOTH)
    assert room.target == Target(17, Reason.AWAY)


def test_an_unknown_presence_never_counts_as_leaving() -> None:
    room = heated("08:00")
    room.send(PresenceEvent(home=False))
    room.after(15 * MINUTE)
    room.send(PresenceEvent(home=None))
    assert room.after(HOUR) is None


def test_an_unknown_presence_keeps_an_empty_home_cool() -> None:
    room = heated("08:00")
    room.send(PresenceEvent(home=False))
    room.after(20 * MINUTE)
    room.send(PresenceEvent(home=None))
    assert room.target.reason is Reason.AWAY


def test_leaving_ends_a_manual_change() -> None:
    room = heated("18:00")
    room.report(SOFA, 23)
    room.send(PresenceEvent(home=False))
    assert room.after(20 * MINUTE) == SetTemperature(17, BOTH)


def test_a_guest_without_a_phone_can_still_turn_up_the_heating() -> None:
    room = heated("18:00")
    room.send(PresenceEvent(home=False))
    room.confirm(room.after(20 * MINUTE))
    room.report(SOFA, 22)
    assert room.after(10) == SetTemperature(22, frozenset({WINDOW}))
    room.send(PresenceEvent(home=False))
    assert room.target == Target(22, Reason.MANUAL)


def test_an_empty_home_is_never_warmer_than_an_occupied_one() -> None:
    room = heated("23:00")
    room.policy = Policy(BOTH, POLICY.schedule, 21, 1200, 7200)
    room.send(PresenceEvent(home=False))
    assert room.after(20 * MINUTE) is None
    assert room.target == Target(18, Reason.SCHEDULE)


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (150, Target(22, Reason.SCHEDULE)),
        (209, Target(22, Reason.SCHEDULE)),
        (210, Target(18, Reason.EARLY)),
        (269, Target(18, Reason.EARLY)),
        (270, Target(18, Reason.SCHEDULE)),
    ],
)
def test_coming_home_late_does_not_warm_the_room_up_again(
    minutes: int, expected: Target
) -> None:
    room = heated("18:00")
    room.send(PresenceEvent(home=False))
    room.after(minutes * MINUTE)
    room.send(PresenceEvent(home=True))
    assert room.target == expected


def test_the_early_temperature_ends_with_its_entry() -> None:
    room = heated("18:00")
    room.send(PresenceEvent(home=False))
    room.after(4 * HOUR)
    room.send(PresenceEvent(home=True))
    room.after(8 * HOUR)
    assert room.target == Target(18, Reason.SCHEDULE)
    room.after(HOUR)
    assert room.target == Target(20, Reason.SCHEDULE)


def test_coming_home_before_it_gets_warmer_follows_the_schedule() -> None:
    room = heated("12:00")
    room.send(PresenceEvent(home=False))
    room.after(290 * MINUTE)
    room.send(PresenceEvent(home=True))
    assert room.target == Target(20, Reason.SCHEDULE)


def test_a_constant_schedule_never_changes_early() -> None:
    room = heated("06:00")
    room.policy = Policy(BOTH, ((time(6), 20), (time(18), 20)), 17, 1200, 7200, HOUR)
    room.send(PresenceEvent(home=False))
    room.after(11 * HOUR)
    room.send(PresenceEvent(home=True))
    assert room.target == Target(20, Reason.SCHEDULE)


def test_a_thermostat_that_is_switched_off_stays_off() -> None:
    room = heated("16:59")
    room.send(ThermostatReportEvent(SOFA, 5, switched_off=True))
    assert room.target.reason is Reason.SCHEDULE
    assert room.after(MINUTE) == SetTemperature(22, frozenset({WINDOW}))


def test_a_thermostat_that_is_switched_on_again_follows_the_schedule() -> None:
    room = heated("16:59")
    room.send(ThermostatReportEvent(SOFA, switched_off=True))
    room.confirm(room.after(MINUTE))
    resumed = room.send(ThermostatReportEvent(SOFA, 20, switched_off=False))
    assert resumed == SetTemperature(22, frozenset({SOFA}))


def test_the_countdown_before_a_change_counts_real_hours_when_the_clocks_change() -> (
    None
):
    policy = Policy(BOTH, ((time(1), 22), (time(3, 30), 18)), 17, 1200, 7200, 2 * HOUR)
    room = Room(datetime(2026, 10, 25, 1, 45, tzinfo=BERLIN), policy)
    room.state = State(away=True)
    room.send(PresenceEvent(home=True))
    assert room.target == Target(22, Reason.SCHEDULE)
