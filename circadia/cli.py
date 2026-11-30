import argparse
import asyncio
import sys
from collections.abc import Coroutine
from datetime import datetime
from pathlib import Path

import yaml

from circadia.config import load
from circadia.replay import replay
from circadia.runtime import serve

__all__ = ["main"]


def main() -> None:
    parser = argparse.ArgumentParser(prog="circadia")
    parser.add_argument("--config", type=Path, default=Path("config/circadia.yaml"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="validate the configuration")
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
    live.add_argument(
        "--simulate-lights",
        action="store_true",
        help="log light commands instead of sending them to the Hue Bridge",
    )
    args = parser.parse_args()
    try:
        config = load(args.config)
        if args.command == "check":
            print(f"Valid configuration for {', '.join(config.rooms)}")
        elif args.command == "replay":
            _run(replay(config, args.trace, args.start))
        else:
            _run(serve(config, args.simulate_lights, config_path=args.config))
    except (ValueError, OSError, KeyError, yaml.YAMLError) as exc:
        parser.exit(2, f"circadia: {exc}\n")
    except KeyboardInterrupt:
        pass


def _run(job: Coroutine[object, object, None]) -> None:
    if sys.platform == "win32":
        # Paho's socket callbacks need add_reader on Windows.
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(job)
    else:
        asyncio.run(job)
