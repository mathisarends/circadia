"""Register the optional API command with the engine's CLI."""

import argparse
from collections.abc import Callable
from pathlib import Path

from circadia.config import load

__all__ = ["configure"]


def configure(add_parser: Callable[..., argparse.ArgumentParser]) -> None:
    parser = add_parser("api", help="serve the live API for phones and screens")
    parser.set_defaults(handler=_serve)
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


def _serve(args: argparse.Namespace) -> None:
    # Keep uvicorn out of the startup path for engine commands.
    import uvicorn  # pylint: disable=import-outside-toplevel

    # Loading the app also imports FastAPI and Canon.
    from server.app import create_app  # pylint: disable=import-outside-toplevel

    # The options live next to the providers that need them.
    from server.infrastructure.di import ApiOptions  # pylint: disable=import-outside-toplevel

    load(args.config)  # Report mistakes in the file before the server starts.
    options = ApiOptions(
        config=args.config, floorplan=args.floorplan, assets=args.assets, offline=args.offline
    )
    uvicorn.run(create_app(options), host=args.host, port=args.port)
