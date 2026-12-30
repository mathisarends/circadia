import argparse
import json
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo

from circadia.calibration import calibrate
from circadia.cli.day import show_day
from circadia.cli.diagnostics import log_to_stderr
from circadia.cli.event_loop import run
from circadia.cli.hardware import devices, init, sync
from circadia.cli.parser import Command, build_parser
from circadia.cli.report import print_calibration, print_report, records
from circadia.config import Config, ConfigError, home_schema, load, render
from circadia.devices import AmbiguousSensorError
from circadia.history import inspect_timeline
from circadia.overview import overview
from circadia.preview import Arrival, Visit, simulate
from circadia.replay import replay
from circadia.runtime import Explanation, discover, explain, serve, sonos_rooms


def main() -> None:
    log_to_stderr()
    parser = build_parser()
    args = parser.parse_args()
    as_json = getattr(args, "json", False)
    try:
        _run_command(args)
    except ConfigError as exc:
        if as_json:
            problems = records(exc.problems)
            print_report(
                {"valid": False, "problems": problems, "error": str(exc)}, as_json=True
            )
            parser.exit(2)
        count = len(exc.problems)
        parser.exit(2, f"{exc}\n{count} problem{'s' if count > 1 else ''} to fix.\n")
    except AmbiguousSensorError as exc:
        if as_json:
            print_report(
                {"error": str(exc), "candidates": exc.candidates}, as_json=True
            )
            parser.exit(2)
        parser.exit(2, f"circadia: {exc}\n")
    except (ValueError, OSError, KeyError) as exc:
        if as_json:
            print_report({"error": str(exc)}, as_json=True)
            parser.exit(2)
        parser.exit(2, f"circadia: {exc}\n")
    except KeyboardInterrupt:
        pass


def _run_command(args: argparse.Namespace) -> None:
    match args.command:
        case Command.SCHEMA:
            print(json.dumps(home_schema(), indent=2, ensure_ascii=False))
        case Command.TIMELINE:
            for entry in inspect_timeline(
                args.database,
                after=args.after,
                simulate=args.simulate,
                rebuild=args.rebuild,
            ):
                print(entry)
        case Command.DISCOVER:
            print_report(run(discover(include_hue=args.hue)), as_json=args.json)
        case Command.SONOS:
            rooms = run(sonos_rooms(args.speaker_ip))
            print_report({"speakers": rooms}, as_json=args.json)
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
            print_calibration(report, as_json=args.json)
        case _:
            _execute(load(args.config), args)


def _execute(config: Config, args: argparse.Namespace) -> None:
    match args.command:
        case Command.CHECK:
            if args.json:
                hints = records(config.hints)
                print_report(
                    {"valid": True, "rooms": list(config.room_names), "hints": hints},
                    as_json=True,
                )
            else:
                for hint in config.hints:
                    print(hint)
                print(f"Valid configuration for {', '.join(config.room_names)}")
        case Command.DAY:
            show_day(config, args)
        case Command.REPLAY:
            run(replay(config, args.trace, args.start))
        case Command.RUN:
            run(
                serve(
                    config,
                    simulate_lights=args.simulate_lights,
                    control_heating=args.control_heating,
                    control_sonos=args.control_sonos,
                    path=args.config,
                )
            )
        case Command.SHOW:
            if args.room not in config.room_names:
                raise ValueError(
                    f"Unknown room {args.room}. "
                    f"Automated rooms: {', '.join(config.room_names)}"
                )
            day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
            report = overview(config, args.room, day)
            if args.json:
                print_report(report, as_json=True)
            else:
                print(render(report), end="")
        case _:
            print_report(_room_report(config, args), as_json=args.json)


def _room_report(config: Config, args: argparse.Namespace) -> Explanation | Arrival:
    _check_room(config, args.room)
    if args.command == Command.EXPLAIN:
        return run(explain(config, args.room))
    day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
    if args.lux is not None and (not isfinite(args.lux) or args.lux < 0):
        raise ValueError("--lux must be a finite nonnegative number")
    if args.at.tzinfo is not None:
        raise ValueError("--at takes a local wall time")
    visit = Visit(day, args.at, lux=args.lux, mode=args.mode, presence=args.presence)
    return run(simulate(config, args.room, visit))


def _check_room(config: Config, room: str) -> None:
    if room not in config.rooms:
        raise ValueError(
            f"Unknown room {room}. Automated rooms: {', '.join(config.rooms)}"
        )
