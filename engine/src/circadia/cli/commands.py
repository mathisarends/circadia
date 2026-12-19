import argparse
import json
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo

from circadia.calibration import calibrate
from circadia.cli.event_loop import run
from circadia.cli.hardware import devices, init, sync
from circadia.cli.parser import Command, HistoryAction, build_parser
from circadia.cli.report import print_calibration, print_report, records
from circadia.config import Config, ConfigError, home_schema, load, render
from circadia.devices import AmbiguousSensorError
from circadia.history import History
from circadia.overview import overview
from circadia.preview import Arrival, Visit, simulate
from circadia.replay import replay
from circadia.runtime import Explanation, discover, explain, serve


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    as_json = getattr(args, "json", False)
    try:
        _run_command(args)
    except ConfigError as exc:
        if as_json:
            problems = records(exc.problems)
            print_report({"valid": False, "problems": problems, "error": str(exc)}, True)
            parser.exit(2)
        count = len(exc.problems)
        parser.exit(2, f"{exc}\n{count} problem{'s' if count > 1 else ''} to fix.\n")
    except AmbiguousSensorError as exc:
        if as_json:
            print_report({"error": str(exc), "candidates": exc.candidates}, True)
            parser.exit(2)
        parser.exit(2, f"circadia: {exc}\n")
    except (ValueError, OSError, KeyError) as exc:
        if as_json:
            print_report({"error": str(exc)}, True)
            parser.exit(2)
        parser.exit(2, f"circadia: {exc}\n")
    except KeyboardInterrupt:
        pass


def _run_command(args: argparse.Namespace) -> None:
    match args.command:
        case Command.SCHEMA:
            print(json.dumps(home_schema(), indent=2, ensure_ascii=False))
        case Command.DISCOVER:
            print_report(run(discover(include_hue=args.hue)), args.json)
        case Command.INIT:
            init(args)
        case Command.SYNC:
            sync(args)
        case Command.ASSIGN | Command.MOVE | Command.IGNORE | Command.DOCTOR:
            devices(args)
        case Command.CALIBRATE:
            report = run(
                calibrate(
                    args.config,
                    args.room,
                    readings=args.lux,
                    samples=args.samples,
                    timeout_seconds=args.timeout,
                    apply=args.apply,
                )
            )
            print_calibration(report, args.json)
        case _:
            _execute(load(args.config), args)


def _execute(config: Config, args: argparse.Namespace) -> None:
    match args.command:
        case Command.CHECK:
            if args.json:
                hints = records(config.hints)
                print_report({"valid": True, "rooms": list(config.rooms), "hints": hints}, True)
            else:
                for hint in config.hints:
                    print(hint)
                print(f"Valid configuration for {', '.join(config.rooms)}")
        case Command.HISTORY:
            _run_history(config, args)
        case Command.REPLAY:
            run(replay(config, args.trace, args.start))
        case Command.RUN:
            run(serve(config, args.simulate_lights, path=args.config))
        case Command.SHOW:
            _check_room(config, args.room)
            day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
            report = overview(config, args.room, day)
            if args.json:
                print_report(report, True)
            else:
                print(render(report), end="")
        case _:
            print_report(_room_report(config, args), args.json)


def _run_history(config: Config, args: argparse.Namespace) -> None:
    history = History(config)
    match args.action:
        case HistoryAction.FORGET:
            print(json.dumps({"deleted": history.forget(args.room)}))
        case HistoryAction.REPORT:
            rows = history.statistics(args.start, args.end, args.room, within_seconds=args.within)
            print(json.dumps(rows, indent=2))
        case HistoryAction.SNAPSHOT:
            print(json.dumps(history.snapshot(args.at, args.room), indent=2))
        case HistoryAction.EXPLAIN:
            print(json.dumps(history.explain(args.event_id), indent=2))
        case HistoryAction.EVENTS:
            for event in history.events(args.start, args.end, args.room):
                print(json.dumps(event, separators=(",", ":")))
        case HistoryAction.EXPORT:
            for frame in history.export(args.start, args.end, args.room):
                print(json.dumps(frame, separators=(",", ":")))


def _room_report(config: Config, args: argparse.Namespace) -> Explanation | Arrival:
    _check_room(config, args.room)
    if args.command == Command.EXPLAIN:
        return run(explain(config, args.room))
    day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
    if args.lux is not None and (not isfinite(args.lux) or args.lux < 0):
        raise ValueError("--lux must be a finite nonnegative number")
    if args.at.tzinfo is not None:
        raise ValueError("--at takes a local wall time")
    visit = Visit(day, args.at, args.lux, args.mode, args.presence)
    return run(simulate(config, args.room, visit))


def _check_room(config: Config, room: str) -> None:
    if room not in config.rooms:
        raise ValueError(f"Unknown room {room}. Automated rooms: {', '.join(config.rooms)}")
