import argparse
import asyncio
import json
import sys
from collections.abc import Coroutine, Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime, time
from math import isfinite
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.calibration import Calibration, calibrate
from circadia.config import (
    Config,
    ConfigError,
    Location,
    Problem,
    home_schema,
    load,
    render,
)
from circadia.files import HomeFile
from circadia.history import History
from circadia.onboarding import draft
from circadia.overview import overview
from circadia.reconcile import Comparison, Inventory, Proposal, reconcile
from circadia.replay import Visit, replay, simulate
from circadia.runtime import discover, explain, serve

__all__ = ["main"]


def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    as_json = getattr(args, "json", False)
    try:
        _run_command(args)
    except ConfigError as exc:
        if as_json:
            problems = _records(exc.problems)
            _print({"valid": False, "problems": problems, "error": str(exc)}, True)
            parser.exit(2)
        count = len(exc.problems)
        parser.exit(2, f"{exc}\n{count} problem{'s' if count > 1 else ''} to fix.\n")
    except (ValueError, OSError, KeyError) as exc:
        if as_json:
            _print({"error": str(exc)}, True)
            parser.exit(2)
        parser.exit(2, f"circadia: {exc}\n")
    except KeyboardInterrupt:
        pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="circadia")
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        default=Path("config/circadia.yaml"),
        help="YAML file of your home (default: %(default)s)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("schema", help="print the JSON Schema of the YAML file")
    _history_options(commands.add_parser("history", help="query or erase the local event history"))
    check = commands.add_parser("check", help="find mistakes in the YAML file")
    listing = commands.add_parser("discover", help="list Zigbee sensors and optional Hue resources")
    listing.add_argument("--hue", action="store_true", help="also read Hue lights and scenes")
    setup = commands.add_parser("init", help="draft the YAML file from Zigbee and Hue")
    _setup_options(setup)
    update = commands.add_parser("sync", help="compare the rooms with Zigbee and Hue")
    _sync_options(update)
    calibration = commands.add_parser("calibrate", help="measure daylight at the switch-on point")
    _calibration_options(calibration)
    preview = commands.add_parser("show", help="show everything that applies to a room")
    why = commands.add_parser("explain", help="read the current decision from MQTT")
    visit = commands.add_parser("simulate", help="simulate an arrival offline")
    for command in (listing, check, preview, why, visit, setup, update, calibration):
        command.add_argument("--json", action="store_true", help="emit structured JSON")
    for command in (preview, why, visit):
        command.add_argument("room")
    for command in (preview, visit):
        command.add_argument("--date", type=date.fromisoformat, help="local date YYYY-MM-DD")
    _visit_options(visit)
    _replay_options(
        commands.add_parser(
            "replay", help="play a trace offline with a virtual clock and simulated lights"
        )
    )
    _api_options(commands.add_parser("api", help="serve the live API for phones and screens"))
    live = commands.add_parser("run", help="run the service against a real MQTT broker")
    live.add_argument(
        "--simulate-lights",
        action="store_true",
        help="log light commands instead of sending them to the Hue Bridge",
    )
    return parser


def _run_command(args: argparse.Namespace) -> None:
    if args.command == "schema":
        print(json.dumps(home_schema(), indent=2, ensure_ascii=False))
    elif args.command == "discover":
        _print(_run(discover(include_hue=args.hue)), args.json)
    elif args.command == "init":
        _init(args)
    elif args.command == "sync":
        _sync(args)
    elif args.command == "api":
        _serve_api(args)
    elif args.command == "calibrate":
        report = _run(
            calibrate(
                args.config,
                args.room,
                readings=args.lux,
                samples=args.samples,
                timeout_seconds=args.timeout,
                apply=args.apply,
            )
        )
        _print_calibration(report, args.json)
    else:
        _execute(load(args.config), args)


def _api_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (%(default)s)")
    parser.add_argument("--port", type=int, default=8780, help="port to listen on (%(default)s)")
    parser.add_argument(
        "--floorplan",
        type=Path,
        metavar="FILE",
        help="where to keep the floor plan (default: floorplan.yaml next to --config)",
    )
    parser.add_argument("--assets", type=Path, metavar="DIR", help="also serve a built frontend")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="connect neither Hue nor MQTT; the floor plan and the preview still work",
    )


def _serve_api(args: argparse.Namespace) -> None:
    try:
        # Only this command needs the api extra, which the engine image leaves out.
        import uvicorn  # pylint: disable=import-outside-toplevel

        # The API package imports FastAPI and Canon from the same extra.
        from circadia.api import ApiOptions, create_app  # pylint: disable=import-outside-toplevel
    except ImportError:
        raise ValueError("Install the API first: uv sync --extra api") from None
    load(args.config)  # Report mistakes in the file before the server starts.
    options = ApiOptions(
        config=args.config, floorplan=args.floorplan, assets=args.assets, offline=args.offline
    )
    uvicorn.run(create_app(options), host=args.host, port=args.port)


def _replay_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("trace", type=Path, help="JSON lines file with the messages to play")
    parser.add_argument(
        "--start",
        type=datetime.fromisoformat,
        default="2026-11-29T17:00:00+01:00",
        help="virtual start time with UTC offset (default: %(default)s)",
    )


def _history_options(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    export = actions.add_parser("export", help="write replay JSONL to stdout")
    events = actions.add_parser("events", help="list recorded events as JSONL")
    report = actions.add_parser(
        "report", help="count automatic shutoffs and corrections by ISO week"
    )
    report.add_argument("--within", type=int, default=20, metavar="SECONDS")
    snapshot = actions.add_parser("snapshot", help="last known room and device states")
    snapshot.add_argument("--at", type=datetime.fromisoformat, required=True)
    explain = actions.add_parser("explain", help="list related events for a durable event ID")
    explain.add_argument("event_id", type=int)
    forget = actions.add_parser("forget", help="delete recorded events, optionally for one room")
    for action in (export, events, report):
        action.add_argument(
            "--from", dest="start", type=datetime.fromisoformat, required=action is export
        )
        action.add_argument(
            "--to", dest="end", type=datetime.fromisoformat, required=action is export
        )
    for action in (export, events, report, snapshot, forget):
        action.add_argument("--room", help="configured room ID, including rooms since removed")


def _run_history(config: Config, args: argparse.Namespace) -> None:
    history = History(config)
    match args.action:
        case "forget":
            print(json.dumps({"deleted": history.forget(args.room)}))
        case "report":
            rows = history.statistics(args.start, args.end, args.room, within_seconds=args.within)
            print(json.dumps(rows, indent=2))
        case "snapshot":
            print(json.dumps(history.snapshot(args.at, args.room), indent=2))
        case "explain":
            print(json.dumps(history.explain(args.event_id), indent=2))
        case "events":
            for event in history.events(args.start, args.end, args.room):
                print(json.dumps(event, separators=(",", ":")))
        case "export":
            for frame in history.export(args.start, args.end, args.room):
                print(json.dumps(frame, separators=(",", ":")))


def _visit_options(visit: argparse.ArgumentParser) -> None:
    visit.add_argument("--at", type=time.fromisoformat, required=True, help="local time HH:MM")
    visit.add_argument("--lux", type=float)
    visit.add_argument("--mode")
    trigger = visit.add_mutually_exclusive_group(required=True)
    trigger.add_argument("--motion", action="store_true")
    trigger.add_argument("--presence", action="store_true")


def _setup_options(parser: argparse.ArgumentParser) -> None:
    _hardware_options(parser)
    parser.add_argument("--timezone", default="Europe/Berlin", help="IANA zone (Europe/Berlin)")
    parser.add_argument(
        "--location",
        nargs=2,
        type=float,
        metavar=("LAT", "LON"),
        help="start evening at local sunset instead of 18:30",
    )
    parser.add_argument(
        "--output", type=Path, metavar="FILE", help="write a new file instead of printing"
    )


def _sync_options(parser: argparse.ArgumentParser) -> None:
    _hardware_options(parser)
    parser.add_argument(
        "--accept", nargs="+", default=[], metavar="KEY", help="save these proposals (or: all)"
    )
    parser.add_argument(
        "--ignore", nargs="+", default=[], metavar="KEY", help="never propose this hardware again"
    )


def _hardware_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--inventory", type=Path, help="read saved discover --hue --json offline")
    parser.add_argument(
        "--assign",
        action="append",
        default=[],
        metavar="IEEE=ROOM",
        help="put a new sensor into this room (repeatable)",
    )
    parser.add_argument("--interactive", action="store_true", help="ask about every device")


def _calibration_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("room")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--lux", nargs="+", type=float, help="use measured values offline")
    source.add_argument("--samples", type=int, default=1, help="distinct live readings (default 1)")
    parser.add_argument("--timeout", type=float, default=60, help="overall wait in seconds")
    parser.add_argument("--apply", action="store_true", help="save the light level")


def _print_calibration(result: Calibration, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result))
        return
    below = result["below_lux"]
    bright = below + result["hysteresis_lux"]
    print(f"{result['room']}  /  {result['samples']} sample(s), median {result['median_lux']:g} lx")
    print(f"Previous threshold      {result['previous_below_lux']:g} lx")
    print(f"Light on entry below    {below} lx")
    print(f"Bright again at         {bright} lx")
    if result["applied"]:
        print("Saved.")
    else:
        print("Preview only. Add --apply to save it on the next measurement.")


def _records(problems: Iterable[Problem]) -> list[dict[str, object]]:
    return [
        {"file": item.file, "line": item.line, "path": item.path, "message": item.message}
        for item in problems
    ]


def _inventory(args: argparse.Namespace) -> object:
    if args.inventory:
        return json.loads(args.inventory.read_text(encoding="utf-8-sig"))
    return _run(discover(include_hue=True))


def _sync(args: argparse.Namespace) -> None:
    file = HomeFile(args.config)
    home = file.config.home
    scenes = set(home.scenes)
    for room in home.rooms.values():
        scenes.update(room.scenes)
    comparison = reconcile(
        home,
        Inventory.model_validate(_inventory(args)),
        assignments=args.assign,
        taken_scenes=scenes,
        choose=_choose_room if args.interactive else None,
    )
    known = {proposal.key: proposal for proposal in comparison.proposals}
    accepted = list(known) if args.accept == ["all"] else args.accept
    ignored = args.ignore
    if args.interactive:
        accepted, ignored = _review(comparison.proposals)
    if unknown := {*accepted, *ignored} - known.keys():
        raise ValueError(f"There is no proposal {', '.join(sorted(unknown))}.")
    changes: dict[tuple[str, ...], object] = {}
    for key in accepted:
        if key not in ignored:
            changes.update(known[key].changes)
    for key in ignored:
        changes.update(known[key].ignoring)
    known_hints = {(hint.place, hint.message) for hint in file.config.hints}
    file.change(changes)
    file.drop_unused_ids()
    file.save()
    consequences = [
        f"{hint.path}: {hint.message}"
        for hint in file.config.hints
        if (hint.place, hint.message) not in known_hints
    ]
    comparison = replace(comparison, notes=(*comparison.notes, *consequences))
    _print_sync(args, comparison, settled={*accepted, *ignored})


def _review(proposals: Iterable[Proposal]) -> tuple[list[str], list[str]]:
    answers: dict[str, list[str]] = {"y": [], "i": [], "": []}
    for proposal in proposals:
        print(f"{proposal.key}: {proposal.message}", file=sys.stderr)
        options = "y to accept, i to ignore for good" if proposal.device else "y to accept"
        print(f"{options}, Enter to skip: ", file=sys.stderr, end="", flush=True)
        answer = sys.stdin.readline().strip().lower()
        answers.get(answer, answers[""]).append(proposal.key)
    return answers["y"], answers["i"]


def _print_sync(args: argparse.Namespace, comparison: Comparison, *, settled: set[str]) -> None:
    open_ones = [item for item in comparison.proposals if item.key not in settled]
    if args.json:
        records = [{"key": item.key, "message": item.message} for item in open_ones]
        report = {"saved": sorted(settled), "proposals": records, "notes": comparison.notes}
        print(json.dumps(report, ensure_ascii=False))
        return
    for item in open_ones:
        print(f"{item.key:<32} {item.message}")
    for note in comparison.notes:
        print(note, file=sys.stderr)
    if settled:
        print(f"Saved {len(settled)} change(s) to {args.config}.")
    elif open_ones:
        print("Nothing changed. Use --accept KEY, --accept all or --ignore KEY.")
    else:
        print(f"{args.config} matches Hue and Zigbee2MQTT.")


def _init(args: argparse.Namespace) -> None:
    if args.output and args.output.exists():
        raise ValueError(f"{args.output} already exists. Use circadia sync or another --output.")
    inventory = _inventory(args)
    location = None
    if args.location:
        location = Location(latitude=args.location[0], longitude=args.location[1])
    result = draft(
        inventory,
        args.timezone,
        args.assign,
        location=location,
        choose=_choose_room if args.interactive else None,
    )
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(result.text)
    if args.json:
        report = {"rooms": result.rooms, "warnings": result.warnings, "yaml": result.text}
        print(json.dumps(report, ensure_ascii=False))
        return
    for warning in result.warnings:
        print(warning, file=sys.stderr)
    if args.output:
        print(f"Created {args.output} for {', '.join(result.rooms)}")
    else:
        print(result.text, end="")


def _choose_room(label: str, rooms: tuple[str, ...], default: str | None) -> str | None:
    options = ", ".join(f"{number} {name}" for number, name in enumerate(rooms, 1))
    print(f"{label} -> {options}", file=sys.stderr)
    while True:
        print(f"Room [{default or 'skip'}], '-' to skip: ", file=sys.stderr, end="", flush=True)
        answer = sys.stdin.readline()
        if not answer:
            raise ValueError("Cancelled. Nothing was written.")
        name = answer.strip()
        if not name:
            return default
        if name == "-":
            return None
        if name.isdecimal() and 1 <= int(name) <= len(rooms):
            return rooms[int(name) - 1]
        if name in rooms:
            return name
        print("Enter a listed number or room name.", file=sys.stderr)


def _execute(config: Config, args: argparse.Namespace) -> None:
    if args.command == "check":
        if args.json:
            hints = _records(config.hints)
            _print({"valid": True, "rooms": list(config.rooms), "hints": hints}, True)
        else:
            for hint in config.hints:
                print(hint)
            print(f"Valid configuration for {', '.join(config.rooms)}")
    elif args.command == "history":
        _run_history(config, args)
    elif args.command == "replay":
        _run(replay(config, args.trace, args.start))
    elif args.command == "run":
        _run(serve(config, args.simulate_lights, path=args.config))
    elif args.command == "show":
        _check_room(config, args.room)
        day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
        report = overview(config, args.room, day)
        if args.json:
            _print(report, True)
        else:
            print(render(report), end="")
    else:
        _print(_room_report(config, args), args.json)


def _check_room(config: Config, room: str) -> None:
    if room not in config.rooms:
        raise ValueError(f"Unknown room {room}. Automated rooms: {', '.join(config.rooms)}")


def _room_report(config: Config, args: argparse.Namespace) -> Mapping[str, object]:
    _check_room(config, args.room)
    if args.command == "explain":
        return _run(explain(config, args.room))
    day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
    if args.lux is not None and (not isfinite(args.lux) or args.lux < 0):
        raise ValueError("--lux must be a finite nonnegative number")
    if args.at.tzinfo is not None:
        raise ValueError("--at takes a local wall time")
    visit = Visit(day, args.at, args.lux, args.mode, args.presence)
    return _run(simulate(config, args.room, visit))


def _print(report: Mapping[str, object], as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False))
        return
    if "reason" in report:
        _describe_decision(report)
        return
    for key, value in report.items():
        label = key.replace("_", " ").capitalize()
        if isinstance(value, dict):
            print(label)
            for name, item in value.items():
                print(f"  {name:<20} {item}")
        elif isinstance(value, list):
            print(label)
            for record in value:
                if isinstance(record, dict):
                    print("  " + "   ".join(str(item) for item in record.values()))
                else:
                    print(f"  {record}")
        else:
            print(f"{label:<24} {value if value is not None else '-'}")


def _describe_decision(report: Mapping[str, object]) -> None:
    explanations = {
        "daylight": "There is enough daylight. Leave the lamps off.",
        "occupied": "The room is occupied. Follow the schedule.",
        "mode": "The active mode chooses the scene.",
        "manual": "Keep the manual choice.",
        "manual_lights": "Keep the adjusted lamps. Other lamps follow the room plan.",
        "manual_off": "Keep the lights off until vacancy, override expiry or explicit resume.",
        "paused": "Automatic scene changes are paused.",
        "hands_off": "The schedule leaves the lamps to you.",
        "bridge_offline": "The Zigbee bridge is unavailable. Leave the lamps alone.",
        "vacant": "The room is empty.",
        "unknown_presence": "Waiting for fresh activity reports.",
        "vacancy_countdown": "Waiting for the vacancy timer before switching off.",
        "warning": "Nobody seems to be here. The lamps are dimmed and go out soon.",
        "fading_out": "The room is empty and the lights are fading out.",
        "light_retry": "The last light command failed. Waiting to retry.",
    }
    print(f"{report['room']}  /  {report.get('at', report.get('observed_at'))}")
    if "target" in report:
        action = "Apply scene" if report.get("commands") else "Skipped scene"
        print(f"{action:<24}{report['target']}")
    else:
        print(f"Current scene           {report.get('scene') or '-'}")
        print(f"Scheduled scene         {report['scheduled_scene']}")
    for key in (
        "active",
        "missing_sensors",
        "unreachable_lights",
        "reconcile_at",
        "mode",
        "mode_source",
        "mode_expires_at",
        "adaptive_brightness",
        "adaptive_kelvin",
        "adaptive_at",
        "daylight_source",
        "ambient_at",
        "vacancy_deadline",
        "manual_until",
        "fading_until",
    ):
        value = report.get(key)
        if value:
            label = key.replace("_", " ").capitalize()
            print(f"{label:<24}{', '.join(value) if isinstance(value, list) else value}")
    _describe_lamps(report)
    lux = report.get("ambient_lux", report.get("lux"))
    reading = f"{lux} lx" if lux is not None else "unknown"
    threshold = report["threshold_lux"]
    limit = "ignored" if threshold is None else f"threshold {threshold:g} lx"
    print(f"Daylight                {reading} ({limit})")
    upcoming = report.get("next_schedule_change")
    if isinstance(upcoming, dict):
        print(f"Next scheduled scene    {upcoming['scene']} at {upcoming['at']}")
    reason = str(report["reason"])
    print(explanations.get(reason, reason))


def _describe_lamps(report: Mapping[str, object]) -> None:
    rules = report.get("lamp_rules")
    if isinstance(rules, dict):
        if rules:
            print("Lamp                    Rule and scene")
        for lamp, rule in rules.items():
            scene = f" -> {rule['scene']}" if rule.get("scene") else ""
            print(f"  {lamp:<22}{rule['rule']}{scene}")
    holds = report.get("manual_lights")
    if isinstance(holds, dict):
        for lamp, hold in holds.items():
            expiry = f" ({hold['until']})" if hold.get("until") else ""
            changes = ", ".join(hold["properties"]) or "adjusted"
            print(f"Manual lamp             {lamp} ({changes}) until {hold['release']}{expiry}")


def _run[T](job: Coroutine[object, object, T]) -> T:
    if sys.platform == "win32":
        # Paho's socket callbacks need add_reader on Windows.
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            return runner.run(job)
    return asyncio.run(job)
