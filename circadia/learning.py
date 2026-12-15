"""Local visit summaries for opt-in room calibration."""

import asyncio
import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date
from math import ceil, floor
from pathlib import Path
from statistics import median
from typing import TypedDict

from circadia.application import Engine, Journal, Observation
from circadia.config import Config
from circadia.domain import (
    ApplyScene,
    OffRequestedEvent,
    Policy,
    SceneRequestedEvent,
    SensorReportEvent,
    zigbee_ready,
)
from circadia.lighting import Dim

_RETENTION_DAYS = 365
_MAX_VISITS = 256
_MIN_VISITS = 6
_SETTLE_SECONDS = 3
_PAIR_SECONDS = 60
_CHOICE_SECONDS = 30
_RETURN_SECONDS = 30


class Estimate(TypedDict):
    room: str
    visits: int
    excluded: dict[str, int]
    reliable_visits: int
    daylight_samples: int
    light_needed: int
    daylight_uncertainty_lux: float | None
    below_lux: int | None
    hysteresis_lux: int | None
    daylight_reason: str
    contribution_samples: int
    median_contribution_lux: float | None
    median_visit_seconds: float | None
    gap_samples: int
    gap_mad_seconds: float | None
    vacancy_seconds: int | None
    vacancy_reason: str


async def start_learning(
    engine: Engine, config: Config, rooms: list[str], directory: Path, log: Journal
) -> None:
    for room in set(rooms):
        if room not in config.rooms:
            raise ValueError(f"Unknown room {room}")
        history = _History(directory, room, config)
        await asyncio.to_thread(history.read, engine.policy(room))
        collector = _Collector(history, log)
        engine.observe(room, collector.record)


def estimate(config: Config, directory: Path, room: str, *, reset: bool = False) -> Estimate:
    if room not in config.rooms:
        raise ValueError(f"Unknown room {room}")
    history = _History(directory, room, config)
    visits = history.read(config.policies()[room], reset=reset)
    return _summarize(room, visits)


def _summarize(room: str, visits: list[sqlite3.Row]) -> Estimate:
    excluded = Counter(v["quality"] for v in visits if v["quality"] != "clean")
    clean = [v for v in visits if v["quality"] == "clean"]
    pairs = [v["gain"] for v in clean if v["gain"] is not None]
    durations = [v["duration"] for v in clean]
    gaps = [v["gap"] for v in clean if v["gap"] is not None]
    samples = [v for v in visits if v["quality"] in ("clean", "choice") and v["lux"] is not None]
    needed = [v["lux"] for v in samples if v["lit"]]
    bright = [v["lux"] for v in samples if not v["lit"]]
    below, buffer, uncertainty, reason = _daylight(needed, bright)
    if len({v["source"] for v in samples}) > 1:
        below, buffer, uncertainty = None, None, None
        reason = "Several sensors reported daylight. Choose one with daylight_from"
        pairs = []
    vacancy, spread, timing = _timing(gaps)
    return {
        "room": room,
        "visits": len(visits),
        "excluded": dict(excluded),
        "reliable_visits": len(clean),
        "daylight_samples": len(samples),
        "light_needed": len(needed),
        "below_lux": below,
        "hysteresis_lux": buffer,
        "daylight_uncertainty_lux": uncertainty,
        "daylight_reason": reason,
        "contribution_samples": len(pairs),
        "median_contribution_lux": median(pairs) if pairs else None,
        "median_visit_seconds": median(durations) if durations else None,
        "gap_samples": len(gaps),
        "gap_mad_seconds": spread,
        "vacancy_seconds": vacancy,
        "vacancy_reason": timing,
    }


def _daylight(
    needed: list[float], bright: list[float]
) -> tuple[int | None, int | None, float | None, str]:
    # Use the edges of the observed range, not a seasonal average of all arrivals.
    if min(len(needed), len(bright)) < _MIN_VISITS:
        return None, None, None, "Need six visits on each side of the daylight threshold"
    lower = sorted(needed)[-3:]
    upper = sorted(bright)[:3]
    low, high = median(lower), median(upper)
    midpoint = (low + high) / 2
    uncertainty = max(abs(high - low) / 2, low - min(lower), max(upper) - high)
    if max(lower) >= min(upper) or uncertainty > midpoint / 4:
        return None, None, uncertainty, "Overlapping or poorly constrained daylight observations"
    below = max(floor(max(lower)) + 1, ceil(midpoint))
    if below > min(upper):
        return None, None, uncertainty, "No integer threshold separates the samples"
    return (
        below,
        ceil(max(1, midpoint * 0.1, uncertainty)),
        uncertainty,
        "Between repeated lit and unlit entries",
    )


def _timing(gaps: list[float]) -> tuple[int | None, float | None, str]:
    if len(gaps) < _MIN_VISITS:
        return None, None, "Need gaps followed by renewed activity in six visits"
    typical = median(gaps)
    spread = median(abs(gap - typical) for gap in gaps)
    if spread > typical / 4 or max(gaps) > typical * 2:
        return None, spread, "Inconsistent gaps between detections"
    delay = ceil(max(gaps) + max(5, typical * 0.25, 3 * spread))
    return max(15, delay), spread, "Longest observed gap plus a margin for variation"


class _History:
    def __init__(self, directory: Path, room: str, config: Config) -> None:
        self._file = directory / "visits.sqlite3"
        self.room = room
        sensors = {k: v.model_dump() for k, v in config.sensors_for(room).items()}
        self._hardware = (sensors, sorted(map(str, config.lights_for(room))))

    def read(self, policy: Policy, *, reset: bool = False) -> list[sqlite3.Row]:
        if not self._file.exists():
            return []
        with self._open(date.today().toordinal()) as db:
            if reset:
                db.execute("DELETE FROM visits WHERE room=?", (self.room,))
                return []
            return db.execute(
                "SELECT * FROM visits WHERE room=? AND hardware=?",
                (self.room, self._key(policy)),
            ).fetchall()

    def save(self, visit: "_Visit", day: int) -> int | None:
        with self._open(day) as db:
            saved = db.execute(
                "INSERT INTO visits VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    self.room,
                    self._key(visit.policy),
                    day,
                    visit.quality,
                    visit.lux,
                    visit.lit,
                    visit.gain,
                    round(visit.duration_seconds, 1),
                    visit.gap,
                    hashlib.sha256(visit.sensor.encode()).hexdigest() if visit.sensor else None,
                ),
            )
            db.execute(
                "DELETE FROM visits WHERE rowid IN (SELECT rowid FROM visits WHERE room=? "
                "ORDER BY rowid DESC LIMIT -1 OFFSET ?)",
                (self.room, _MAX_VISITS),
            )
            return saved.lastrowid

    def extend_gap(self, row: int, gap: float, day: int) -> None:
        with self._open(day) as db:
            db.execute("UPDATE visits SET gap=? WHERE rowid=? AND room=?", (gap, row, self.room))

    def _key(self, policy: Policy) -> str:
        # Keep raw IEEE addresses and Hue identifiers out of the database.
        payload = json.dumps((self._hardware, policy.ambient.sensor), sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()

    @contextmanager
    def _open(self, day: int) -> Generator[sqlite3.Connection]:
        self._file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        try:
            with closing(sqlite3.connect(self._file)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA secure_delete=ON")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS visits (room TEXT, hardware TEXT, day INTEGER, "
                    "quality TEXT, lux REAL, lit INTEGER, gain REAL, duration REAL, gap REAL, "
                    "source TEXT)"
                )
                with db:
                    db.execute("DELETE FROM visits WHERE day <= ?", (day - _RETENTION_DAYS,))
                    yield db
        except sqlite3.Error as exc:
            raise ValueError(f"Cannot access local visit history: {exc}") from exc


class _Collector:
    def __init__(self, history: _History, log: Journal) -> None:
        self._history = history
        self._log = log
        self._visit: _Visit | None = None
        self._ended: _Ended | None = None

    async def record(self, observation: Observation) -> None:
        state = observation.after
        if state.occupied and not observation.before.occupied:
            await self._returned(observation)
            self._visit = _Visit.begin(observation)
        visit = self._visit
        if visit is None:
            return
        visit.observe(observation)
        if state.occupied:
            return
        self._visit = None
        day = observation.local.date().toordinal()
        try:
            row = await asyncio.to_thread(self._history.save, visit, day)
        except (ValueError, OSError) as exc:
            self._log.record("learning_error", self._history.room, error=str(exc))
            return
        if row is not None and visit.quality == "clean" and visit.gap_start is not None:
            self._ended = _Ended(row, visit, visit.gap_start, observation.elapsed)

    async def _returned(self, observation: Observation) -> None:
        """Count an immediate return as a gap that the countdown was too short to cover."""
        ended, self._ended = self._ended, None
        if (
            ended is None
            or observation.before.occupied is None
            or observation.elapsed - ended.at > _RETURN_SECONDS
            or not ended.visit.reliable(observation)
        ):
            return
        gap = round(observation.elapsed - ended.gap_start, 1)
        day = observation.local.date().toordinal()
        try:
            await asyncio.to_thread(self._history.extend_gap, ended.row, gap, day)
        except (ValueError, OSError) as exc:
            self._log.record("learning_error", self._history.room, error=str(exc))


@dataclass
class _Visit:
    policy: Policy
    start: float
    sensor: str | None
    lux: float | None
    lit: bool
    quality: str = "clean"
    gain: float | None = None
    settled_at: float | None = None
    gap_start: float | None = None
    gap: float | None = None
    duration_seconds: float = 0

    @classmethod
    def begin(cls, obs: Observation) -> "_Visit":
        before = obs.before
        sample = obs.after.context.ambient
        visit = cls(obs.policy, obs.elapsed, None, None, bool(obs.after.light_on))
        if before.context.fading_until is not None and before.context.fading_until > obs.elapsed:
            visit.quality = "fade"
        elif before.light_on or before.manual_override or before.context.holds:
            visit.quality = "manual"
        elif sample and 0 <= obs.elapsed - sample.at <= obs.policy.ambient.max_age_seconds:
            if before.light_on is False or obs.policy.rules.adaptive:
                visit.lux = sample.lux
                visit.sensor = sample.sensor
        return visit

    def reliable(self, obs: Observation) -> bool:
        state = obs.after
        return (
            self.policy is obs.policy
            and zigbee_ready(obs.policy, state)
            and (
                not self.policy.ambient.sensor or self.policy.ambient.sensor in state.online_sensors
            )
            and (not self.sensor or self.sensor in state.online_sensors)
            and not state.context.unreachable_lights
            and state.context.recovery is None
            and state.automatic_scene_retry_at is None
            and state.turn_off_retry_at is None
        )

    def observe(self, obs: Observation) -> None:
        state = obs.after
        if not self.reliable(obs):
            self.quality = "unreliable"
        elif self.quality == "clean":
            if state.context.mode or state.automatic_scenes_paused_until is not None:
                self.quality = "override"
            elif state.manual_override or state.context.holds:
                self._manual(obs)
        if self.quality != "clean":
            return
        if isinstance(obs.command, ApplyScene | Dim):
            # A second scene, zone change, adaptation or warning invalidates the first pair.
            if obs.elapsed == self.start:
                self.settled_at = obs.elapsed + obs.command.transition_seconds + _SETTLE_SECONDS
            else:
                self.settled_at = None
        if isinstance(obs.event, SensorReportEvent):
            self._activity(obs.event, obs.elapsed, state.context.leaving)
            self._pair(obs.event, obs.elapsed)

    def _manual(self, obs: Observation) -> None:
        self.quality = "manual"
        if obs.elapsed - self.start > _CHOICE_SECONDS or self.lux is None:
            return
        # An explicit early whole-room reversal provides a label, never a lamp sample.
        if isinstance(obs.event, OffRequestedEvent) and self.lit:
            self.lit = False
        elif isinstance(obs.event, SceneRequestedEvent) and not self.lit:
            self.lit = True
        else:
            return
        self.quality = "choice"

    def _activity(self, event: SensorReportEvent, now: float, leaving: bool) -> None:
        if event.active and event.sensor in self.policy.sensors:
            if self.gap_start is not None and now > self.gap_start:
                self.gap = max(self.gap or 0, round(now - self.gap_start, 1))
            self.gap_start = None if self.policy.presence else now
            self.duration_seconds = now - self.start
        elif leaving and self.gap_start is None:
            self.gap_start = now
            self.duration_seconds = now - self.start

    def _pair(self, event: SensorReportEvent, now: float) -> None:
        if (
            self.lux is None
            or self.sensor != event.sensor
            or event.lux is None
            or event.lux_age_seconds > self.policy.ambient.max_age_seconds
        ):
            return
        at = now - event.lux_age_seconds
        if self.settled_at is not None and self.settled_at <= at <= self.start + _PAIR_SECONDS:
            self.gain = round(event.lux - self.lux, 1)
            self.settled_at = None


@dataclass(frozen=True)
class _Ended:
    """A saved visit whose occupant may still turn out to be in the room."""

    row: int
    visit: _Visit
    gap_start: float
    at: float
