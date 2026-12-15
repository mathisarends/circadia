"""Estimate the daylight gate at a resident's chosen switch-on point."""

import asyncio
from collections.abc import Mapping
from contextlib import aclosing
from datetime import UTC, datetime
from math import ceil, isfinite
from pathlib import Path
from statistics import median
from typing import Any, TypedDict

from circadia.adapters.diagnostics import room_reports
from circadia.config import MqttSettings
from circadia.domain import Policy
from circadia.files import HomeFile
from circadia.learning import Estimate, estimate

# Converting monotonic time to UTC on each publication can move the same sample slightly.
_SAME_SAMPLE_SECONDS = 0.1


class Calibration(TypedDict):
    room: str
    samples: int
    median_lux: float
    previous_below_lux: float
    below_lux: int
    hysteresis_lux: int
    applied: bool


class Review(Estimate):
    diff: str
    applied: bool
    reset: bool


def review_history(
    path: Path, room: str, directory: Path, *, apply: bool = False, reset: bool = False
) -> Review:
    if apply and reset:
        raise ValueError("Choose either apply or reset")
    file = HomeFile(path)
    report = estimate(file.config, directory, room, reset=reset)
    below, buffer = report["below_lux"], report["hysteresis_lux"]
    if below is not None and buffer is not None:
        file.change(_daylight(file, room, below, buffer))
    seconds = report["vacancy_seconds"]
    if seconds is not None and seconds != file.config.rooms[room].settings.turn_off_after:
        file.change({("rooms", room, "turn_off_after"): f"{seconds}s"})
    diff = file.diff()
    if apply and diff:
        file.save()
    return {**report, "diff": diff, "applied": apply and bool(diff), "reset": reset}


async def calibrate(
    path: Path,
    room: str,
    *,
    readings: list[float] | None,
    samples: int,
    timeout_seconds: float,
    apply: bool,
) -> Calibration:
    file = await asyncio.to_thread(HomeFile, path)
    if room not in file.config.rooms:
        raise ValueError(f"Unknown room {room}")
    if samples < 1 or not isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("Use a positive sample count and timeout")
    previous = file.config.rooms[room].settings.dark_below_lux
    if readings is None:
        policy = file.config.rooms[room].policy
        readings = await _measure(room, policy, samples, timeout_seconds)
    if not readings or any(not isfinite(lux) or lux < 0 for lux in readings):
        raise ValueError("Use finite, non-negative lux readings")
    level = median(readings)
    if level <= 0 or not isfinite(level):
        raise ValueError("No useful daylight. Repeat at dusk before the room is fully dark.")
    deviation = median([abs(lux - level) for lux in readings])
    if deviation > level / 4:
        raise ValueError("Daylight changed too much. Repeat under steady light.")
    # The engine uses strict '<'. The observed switch-on point must be included.
    threshold = int(level) + 1
    buffer = ceil(max(1, level * 0.10, 3 * deviation))
    if apply:
        file.change(_daylight(file, room, threshold, buffer))
        await asyncio.to_thread(file.save)
    return {
        "room": room,
        "samples": len(readings),
        "median_lux": level,
        "previous_below_lux": previous,
        "below_lux": threshold,
        "hysteresis_lux": buffer,
        "applied": apply,
    }


async def _measure(room: str, policy: Policy, count: int, timeout_seconds: float) -> list[float]:
    source = policy.ambient.sensor
    values: list[float] = []
    previous: datetime | None = None
    try:
        async with (
            asyncio.timeout(timeout_seconds),
            aclosing(room_reports(room, MqttSettings())) as reports,
        ):
            async for state in reports:
                sensor = state.get("ambient_sensor")
                if not sensor:
                    continue
                if source is None and sensor not in policy.sensors:
                    raise ValueError("Unknown daylight sensor. Check the running configuration.")
                if source is not None and sensor != source:
                    raise ValueError(
                        "Several sensors report daylight. Choose one with daylight_from."
                    )
                at, reading = _sample(state, policy.ambient.max_age_seconds)
                if previous is not None and (at - previous).total_seconds() <= _SAME_SAMPLE_SECONDS:
                    continue
                source = sensor
                previous = at
                values.append(reading)
                if len(values) == count:
                    return values
    except TimeoutError as exc:
        raise ValueError(
            f"Collected {len(values)}/{count} daylight readings. Check the running service, "
            "sensor and MQTT access or increase --timeout."
        ) from exc
    raise ValueError("Room stream ended during calibration")


def _sample(state: dict[str, Any], max_age_seconds: float) -> tuple[datetime, float]:
    if state.get("bridge") is not True or state["ambient_sensor"] not in state.get("online", []):
        raise ValueError("Daylight sensor or Zigbee bridge offline")
    if state.get("light_on") is not False or state.get("fading_until") is not None:
        raise ValueError("Wait until the room lights are confirmed off and the fade has finished")
    stamp = state.get("ambient_at")
    lux = state.get("ambient_lux")
    if not isinstance(stamp, str) or isinstance(lux, bool) or not isinstance(lux, (int, float)):
        raise ValueError("Missing or invalid ambient daylight reading")
    at = datetime.fromisoformat(stamp)
    if at.tzinfo is None or not 0 <= (datetime.now(UTC) - at).total_seconds() <= max_age_seconds:
        raise ValueError("Stale or future daylight reading. Wait for fresh sensor data.")
    return at, lux


def _daylight(
    file: HomeFile, room: str, below: int, buffer: int
) -> Mapping[tuple[str, ...], object]:
    """The entries that have to change."""
    settings = file.config.rooms[room].settings
    changes: dict[tuple[str, ...], object] = {}
    if settings.dark_below_lux != below:
        changes["rooms", room, "dark_below_lux"] = below
    if settings.hysteresis_lux != buffer:
        changes["rooms", room, "hysteresis_lux"] = buffer
    return changes
