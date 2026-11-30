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
    commands.add_parser("check")
    sim = commands.add_parser("replay")
    sim.add_argument("trace", type=Path)
    sim.add_argument("--start", type=datetime.fromisoformat, default="2026-11-29T17:00:00+01:00")
    commands.add_parser("run").add_argument("--simulate-lights", action="store_true")
    args = parser.parse_args()
    try:
        config = load(args.config)
        if args.command == "check":
            print(f"Valid configuration for {', '.join(config.rooms)}")
        elif args.command == "replay":
            _run(replay(config, args.trace, args.start))
        else:
            _run(serve(config, args.simulate_lights))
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
