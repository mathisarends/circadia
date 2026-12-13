"""Estimate the daylight gate at a resident's chosen switch-on point."""

import asyncio
import os
import stat
from contextlib import aclosing
from datetime import UTC, datetime
from difflib import unified_diff
from math import ceil, isfinite
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile
from typing import Any, TypedDict

import yaml

from circadia.adapters.diagnostics import room_reports
from circadia.config import Config, DaylightRule, MqttSettings, parse_config
from circadia.domain import Policy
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
    original = path.read_bytes()
    config = parse_config(original.decode("utf-8-sig"))
    report = estimate(config, directory, room, reset=reset)
    source = original.decode("utf-8")
    updated = source
    below, buffer = report["below_lux"], report["hysteresis_lux"]
    if below is not None and buffer is not None:
        updated = _daylight_edit(updated, config, room, below, buffer)
    seconds = report["vacancy_seconds"]
    if seconds is not None:
        updated = _vacancy_edit(updated, parse_config(updated), room, seconds)
    diff = "".join(
        unified_diff(
            source.splitlines(True), updated.splitlines(True), fromfile=path.name, tofile=path.name
        )
    )
    if apply and diff:
        _replace(path, original, updated.encode("utf-8"))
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
    original = await asyncio.to_thread(path.read_bytes)
    config = parse_config(original.decode("utf-8-sig"))
    if room not in config.rooms:
        raise ValueError(f"Unknown room {room}")
    if samples < 1 or not isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("Use a positive sample count and timeout")
    policy = config.policies()[room]
    if readings is None:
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
        updated = _daylight_edit(original.decode("utf-8"), config, room, threshold, buffer)
        await asyncio.to_thread(_replace, path, original, updated.encode("utf-8"))
    return {
        "room": room,
        "samples": len(readings),
        "median_lux": level,
        "previous_below_lux": policy.daylight,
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
                    raise ValueError("Mixed daylight sources. Set daylight.sensor and try again.")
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


def _vacancy_edit(source: str, config: Config, room: str, seconds: int) -> str:
    current = config.rooms[room]
    key = "timeout" if current.timeout is not None else "vacant_after"
    rooms = {**config.rooms, room: current.model_copy(update={key: seconds})}
    root = yaml.compose(source, Loader=yaml.SafeLoader)
    target = _get(_get(root, "rooms"), room)
    updated = _patch(source, target, {key: f"{seconds}s"})
    if parse_config(updated) != config.model_copy(update={"rooms": rooms}):
        raise ValueError("Edit would affect other settings. Apply the preview manually.")
    return updated


def _daylight_edit(source: str, config: Config, room: str, below: int, buffer: int) -> str:
    current = config.rooms[room]
    daylight = current.daylight if current.daylight is not None else config.defaults.daylight
    fields = daylight.model_dump(exclude_unset=True) if isinstance(daylight, DaylightRule) else {}
    fields.update(below_lux=below, hysteresis_lux=buffer)
    rule = DaylightRule.model_validate(fields)
    rooms = {**config.rooms, room: current.model_copy(update={"daylight": rule})}
    root = yaml.compose(source, Loader=yaml.SafeLoader)
    target = _get(_get(root, "rooms"), room)
    existing = _get(target, "daylight")
    if isinstance(existing, yaml.MappingNode):
        source = _patch(source, existing, {"below_lux": str(below), "hysteresis_lux": str(buffer)})
    else:
        inline = yaml.safe_dump(fields, default_flow_style=True, sort_keys=False, width=1000)
        source = _patch(source, target, {"daylight": inline.strip()})
    if parse_config(source) != config.model_copy(update={"rooms": rooms}):
        raise ValueError("Edit would affect other settings. Apply the preview manually.")
    return source


def _get(node: yaml.Node | None, key: str) -> yaml.Node | None:
    if not isinstance(node, yaml.MappingNode):
        raise ValueError("Cannot locate the room mapping. Apply the preview manually.")
    return next((value for name, value in node.value if name.value == key), None)


def _patch(source: str, node: yaml.Node | None, updates: dict[str, str]) -> str:
    # YAML source marks keep comments, quoting, line endings and unrelated keys byte-identical.
    if not isinstance(node, yaml.MappingNode) or not node.value:
        raise ValueError("Cannot locate the daylight rule. Apply the preview manually.")
    edits: list[tuple[int, int, str]] = []
    first = node.value[0][0].start_mark
    newline = "\r\n" if "\r\n" in source else "\n"
    separator = ", " if node.flow_style else newline + " " * first.column
    for key, text in updates.items():
        old = _get(node, key)
        if old is None:
            edits.append((first.index, first.index, f"{key}: {text}{separator}"))
        else:
            edits.append((old.start_mark.index, old.end_mark.index, text))
    for start, end, text in sorted(edits, reverse=True):
        source = source[:start] + text + source[end:]
    return source


def _replace(path: Path, original: bytes, updated: bytes) -> None:
    if path.is_symlink():
        raise ValueError("Use the real configuration path for --apply")
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(updated)
        temp.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != original:
            raise ValueError("Configuration changed during calibration. Please try again.")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
