import argparse
import asyncio
import json
import sys
from collections.abc import Coroutine, Mapping
from datetime import date, datetime, time
from math import isfinite
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from circadia.calibration import Calibration, Review, calibrate, review_history
from circadia.config import Config, Location, load
from circadia.onboarding import draft
from circadia.replay import Visit, plan, replay, simulate
from circadia.runtime import discover, explain, serve

__all__ = ["main"]


def main() -> None:
    parser = argparse.ArgumentParser(prog="circadia")
    parser.add_argument("--config", type=Path, default=Path("config/circadia.yaml"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("schema", help="print the JSON Schema for the YAML editor")
    check = commands.add_parser("check", help="validate the configuration")
    listing = commands.add_parser("discover", help="list Zigbee sensors and optional Hue resources")
    listing.add_argument("--hue", action="store_true", help="also read Hue lights and scenes")
    setup = commands.add_parser("init", help="draft a room plan from Zigbee and Hue")
    _setup_options(setup)
    calibration = commands.add_parser("calibrate", help="measure daylight at the switch-on point")
    _calibration_options(calibration)
    preview = commands.add_parser("plan", help="show the effective local schedule for a room")
    why = commands.add_parser("explain", help="read the current decision from MQTT")
    visit = commands.add_parser("simulate", help="simulate an arrival offline")
    for command in (listing, check, preview, why, visit, setup, calibration):
        command.add_argument("--json", action="store_true", help="emit structured JSON")
    for command in (preview, why, visit):
        command.add_argument("room")
    for command in (preview, visit):
        command.add_argument("--date", type=date.fromisoformat, help="local date YYYY-MM-DD")
    _visit_options(visit)

    sim = commands.add_parser(
        "replay", help="play a trace offline with a virtual clock and simulated lights"
    )
    sim.add_argument("trace", type=Path, help="JSON lines file with the messages to play")
    sim.add_argument(
        "--start",
        type=datetime.fromisoformat,
        default="2026-11-29T17:00:00+01:00",
        help="virtual start time with UTC offset (default: %(default)s)",
    )
    live = commands.add_parser("run", help="run the service against a real MQTT broker")
    _learning_options(
        commands.add_parser("learn", help="review room calibration from visits"), live
    )
    live.add_argument(
        "--simulate-lights",
        action="store_true",
        help="log light commands instead of sending them to the Hue Bridge",
    )
    args = parser.parse_args()
    try:
        if args.command == "schema":
            print(json.dumps(Config.model_json_schema(), indent=2))
        elif args.command == "discover":
            _print(_run(discover(include_hue=args.hue)), args.json)
        elif args.command == "init":
            _init(args)
        elif args.command == "learn":
            result = review_history(
                args.config, args.room, args.history_dir, apply=args.apply, reset=args.reset
            )
            _print_review(result, args.json)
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
    except (ValueError, OSError, KeyError, yaml.YAMLError) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"error": str(exc)}))
            parser.exit(2)
        parser.exit(2, f"circadia: {exc}\n")
    except KeyboardInterrupt:
        pass


def _visit_options(visit: argparse.ArgumentParser) -> None:
    visit.add_argument("--at", type=time.fromisoformat, required=True, help="local time HH:MM")
    visit.add_argument("--lux", type=float)
    visit.add_argument("--mode")
    trigger = visit.add_mutually_exclusive_group(required=True)
    trigger.add_argument("--motion", action="store_true")
    trigger.add_argument("--presence", action="store_true")


def _learning_options(review: argparse.ArgumentParser, live: argparse.ArgumentParser) -> None:
    live.add_argument(
        "--learn",
        metavar="ROOM",
        action="append",
        help="record local visit summaries for this room (repeatable)",
    )
    for parser in (review, live):
        parser.add_argument(
            "--history-dir",
            type=Path,
            default=Path("local/learning"),
            help="private local directory (default: %(default)s)",
        )
    review.add_argument("room")
    review.add_argument("--json", action="store_true", help="emit structured JSON")
    action = review.add_mutually_exclusive_group()
    action.add_argument(
        "--apply", action="store_true", help="write supported changes to the room plan"
    )
    action.add_argument("--reset", action="store_true", help="delete this room's saved visits")


def _setup_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--inventory", type=Path, help="read saved discover --hue --json offline")
    parser.add_argument("--timezone", default="Europe/Berlin", help="IANA zone (Europe/Berlin)")
    parser.add_argument(
        "--location",
        nargs=2,
        type=float,
        metavar=("LAT", "LON"),
        help="start evening at local sunset instead of 18:30",
    )
    parser.add_argument(
        "--assign",
        action="append",
        default=[],
        metavar="IEEE=ROOM",
        help="map one sensor to a Hue room alias (repeatable)",
    )
    parser.add_argument("--interactive", action="store_true", help="review sensor assignments")
    parser.add_argument("--output", type=Path, help="create a new file instead of printing YAML")


def _calibration_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("room")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--lux", nargs="+", type=float, help="use measured values offline")
    source.add_argument("--samples", type=int, default=1, help="distinct live readings (default 1)")
    parser.add_argument("--timeout", type=float, default=60, help="overall wait in seconds")
    parser.add_argument("--apply", action="store_true", help="save the room's daylight rule")


def _print_review(report: Review, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report))
        return
    room = report["room"]
    if report["reset"]:
        print(f"Deleted saved visits for {room}. The room plan is unchanged.")
        return
    print(
        f"{room}  /  {report['visits']} visits, {report['reliable_visits']} without interruptions"
    )
    for reason, count in sorted(report["excluded"].items()):
        print(f"Skipped for timing      {reason} ({count})")
    print(
        f"Daylight                {report['daylight_samples']} entries, "
        f"{report['light_needed']} lit"
    )
    print(f"                        {report['daylight_reason']}")
    if report["daylight_uncertainty_lux"] is not None:
        print(f"Boundary uncertainty    {report['daylight_uncertainty_lux']:g} lx")
    if report["median_contribution_lux"] is not None:
        print(
            f"Median lamp difference  {report['median_contribution_lux']:g} lx "
            f"({report['contribution_samples']} pairs)"
        )
    if report["median_visit_seconds"] is not None:
        print(f"Median visit            {report['median_visit_seconds']:g} s")
    print(f"Vacancy                 {report['gap_samples']} visits with gaps")
    print(f"                        {report['vacancy_reason']}")
    if report["gap_mad_seconds"] is not None:
        print(f"Median abs. deviation   {report['gap_mad_seconds']:g} s")
    if report["diff"]:
        print(report["diff"])
        print("Saved the room plan." if report["applied"] else "Preview only. Use --apply to save.")
    else:
        print("No changes to the room plan.")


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
        print("Saved the room's daylight rule.")
    else:
        print("Preview only. Add --apply to save the rule on the next measurement.")


def _init(args: argparse.Namespace) -> None:
    if args.output and args.output.exists():
        raise ValueError(f"{args.output} already exists. Choose a new --output path.")
    if args.inventory:
        inventory = json.loads(args.inventory.read_text(encoding="utf-8-sig"))
    else:
        inventory = _run(discover(include_hue=True))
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
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(result.yaml)
    if args.json:
        print(json.dumps({"rooms": result.rooms, "warnings": result.warnings, "yaml": result.yaml}))
        return
    for warning in result.warnings:
        print(warning, file=sys.stderr)
    if args.output:
        print(f"Created {args.output} for {', '.join(result.rooms)}")
    else:
        print(result.yaml, end="")


def _choose_room(label: str, rooms: tuple[str, ...], default: str | None) -> str | None:
    options = ", ".join(f"{number} {name}" for number, name in enumerate(rooms, 1))
    print(f"{label} -> {options}", file=sys.stderr)
    while True:
        print(f"Room [{default or 'skip'}], '-' to skip: ", file=sys.stderr, end="", flush=True)
        answer = sys.stdin.readline()
        if not answer:
            raise ValueError("Setup cancelled. No plan written.")
        name = answer.strip()
        if not name:
            return default
        if name == "-":
            return None
        if name.isdecimal() and 1 <= int(name) <= len(rooms):
            return rooms[int(name) - 1]
        if name in rooms:
            return name
        print("Enter a listed number or room alias.", file=sys.stderr)


def _execute(config: Config, args: argparse.Namespace) -> None:
    if args.command == "check":
        if args.json:
            _print({"valid": True, "rooms": list(config.rooms)}, True)
        else:
            print(f"Valid configuration for {', '.join(config.rooms)}")
    elif args.command == "replay":
        _run(replay(config, args.trace, args.start))
    elif args.command == "run":
        _run(
            serve(
                config,
                args.simulate_lights,
                config_path=args.config,
                learn=args.learn,
                history_dir=args.history_dir,
            )
        )
    else:
        _print(_room_report(config, args), args.json)


def _room_report(config: Config, args: argparse.Namespace) -> Mapping[str, object]:
    if args.room not in config.rooms:
        raise ValueError(f"Unknown room {args.room}")
    if args.command == "explain":
        return _run(explain(config, args.room))
    day = args.date or datetime.now(ZoneInfo(config.timezone)).date()
    if args.command == "plan":
        return plan(config, args.room, day)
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
        "bridge_offline": "The Zigbee bridge is unavailable. Leave the lamps alone.",
        "vacant": "The room is empty.",
        "unknown_presence": "Waiting for fresh activity reports.",
        "vacancy_countdown": "Waiting for the vacancy timer before switching off.",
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
    print(f"Daylight                {reading} (threshold {report['threshold_lux']} lx)")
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
