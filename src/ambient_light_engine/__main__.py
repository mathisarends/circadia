"""Command line entry point for offline configuration and simulation."""

from __future__ import annotations

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path

from ambient_light_engine.config import load_config
from ambient_light_engine.domain.engine import AmbientEngine
from ambient_light_engine.domain.models import SensorEvent, SensorKind


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambient lighting engine")
    parser.add_argument("--config", type=Path, default=Path("config/example.yaml"))
    parser.add_argument("--simulate", action="store_true", help="run an offline example event")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    rooms = load_config(args.config)
    logging.info("Loaded %d room(s): %s", len(rooms), ", ".join(rooms))
    if args.simulate:
        room_name, room = next(iter(rooms.items()))
        sensor_id = next(
            sensor for sensor, kind in room.sensors.items() if kind is SensorKind.MOTION
        )
        engine = AmbientEngine(rooms)
        for command in engine.handle(
            SensorEvent(room_name, sensor_id, SensorKind.MOTION, True, datetime.now(UTC))
        ):
            logging.info("Simulation command: %s", command)


if __name__ == "__main__":
    main()
