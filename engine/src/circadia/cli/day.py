import argparse
from collections.abc import Iterable
from datetime import datetime, time
from zoneinfo import ZoneInfo

from circadia.cli.event_loop import run
from circadia.cli.report import print_report
from circadia.config import Config
from circadia.day import DayEvent, DayStep, simulate_day


def show_day(config: Config, args: argparse.Namespace) -> None:
    day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
    steps = run(simulate_day(config, day, _day_events(args)))
    if args.json:
        print_report(
            {"day": day.isoformat(), "timezone": config.timezone, "steps": steps},
            as_json=True,
        )
    else:
        _print_day(steps)


def _day_events(args: argparse.Namespace) -> Iterable[DayEvent]:
    for kind in ("leave", "return", "visit", "clear", "turn"):
        for value in getattr(args, kind):
            room, _, rest = value.rpartition("@")
            at, separator, number = rest.partition("=")
            if separator and kind not in ("turn", "visit"):
                raise ValueError(f"--{kind} does not take a value")
            amount = float(number) if separator else None
            yield DayEvent(
                kind=kind,
                room=room or None,
                at=time.fromisoformat(at),
                temperature=amount if kind == "turn" else None,
                lux=amount if kind == "visit" else None,
            )


def _print_day(steps: list[DayStep]) -> None:
    for step in steps:
        parts = [step["at"], step["room"]]
        if step["scheduled_scene"] is not None:
            parts.append(
                f"{step['scene'] or 'off'} ({step['lighting_reason']}, "
                f"plan {step['scheduled_scene']})"
            )
        if step["temperature"] is not None:
            parts.append(f"{step['temperature']:g} °C ({step['heating_reason']})")
        print("  ".join(parts))
