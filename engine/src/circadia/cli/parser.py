import argparse
from datetime import date, datetime, time
from importlib.metadata import version
from pathlib import Path

_ACTIONS = {
    "assign": "assign a Zigbee sensor to a room",
    "move": "move an assigned sensor to another room",
    "ignore": "remove a sensor from automation and future proposals",
    "doctor": "inspect all rooms against the hardware without writing",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="circadia")
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('ambient-light-engine')}"
    )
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
    for action in ("assign", "move", "ignore", "doctor"):
        _device_options(commands.add_parser(action, help=_ACTIONS[action]), action)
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
    live = commands.add_parser("run", help="run the service against a real MQTT broker")
    live.add_argument(
        "--simulate-lights",
        action="store_true",
        help="log light commands instead of sending them to the Hue Bridge",
    )
    return parser


def _device_options(parser: argparse.ArgumentParser, action: str) -> None:
    parser.add_argument("--json", action="store_true", help="emit structured JSON")
    parser.add_argument("--inventory", type=Path, help="read saved discover --hue --json offline")
    if action != "doctor":
        parser.add_argument("sensor", help="Zigbee2MQTT name or IEEE address")
        parser.add_argument("--dry-run", action="store_true", help="validate without saving")
        if action != "ignore":
            parser.add_argument("room", help="room key in the YAML file")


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
    related = actions.add_parser("explain", help="list related events for a durable event ID")
    related.add_argument("event_id", type=int)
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
        metavar="NAME_OR_IEEE=ROOM",
        help="put a new sensor into this room (repeatable)",
    )
    parser.add_argument("--dry-run", action="store_true", help="preview without saving")
    parser.add_argument("--interactive", action="store_true", help="ask about every device")


def _calibration_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("room")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--lux", nargs="+", type=float, help="use measured values offline")
    source.add_argument("--samples", type=int, default=1, help="distinct live readings (default 1)")
    parser.add_argument("--timeout", type=float, default=60, help="overall wait in seconds")
    parser.add_argument("--apply", action="store_true", help="save the light level")


def _visit_options(visit: argparse.ArgumentParser) -> None:
    visit.add_argument("--at", type=time.fromisoformat, required=True, help="local time HH:MM")
    visit.add_argument("--lux", type=float)
    visit.add_argument("--mode")
    trigger = visit.add_mutually_exclusive_group(required=True)
    trigger.add_argument("--motion", action="store_true")
    trigger.add_argument("--presence", action="store_true")


def _replay_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("trace", type=Path, help="JSON lines file with the messages to play")
    parser.add_argument(
        "--start",
        type=datetime.fromisoformat,
        default="2026-11-29T17:00:00+01:00",
        help="virtual start time with UTC offset (default: %(default)s)",
    )
