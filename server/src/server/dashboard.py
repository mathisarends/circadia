import argparse
from pathlib import Path

import uvicorn

from circadia.config import load
from server.app import create_dashboard

__all__ = ["main"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview a Circadia lighting plan locally.")
    parser.add_argument("--config", type=Path, default=Path("config/preview/circadia.yaml"))
    parser.add_argument("--assets", type=Path, default=Path("frontend/dist"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not (args.assets / "index.html").is_file() or not (args.assets / "assets").is_dir():
        parser.error("Build the dashboard first with npm --prefix frontend run build")
    load(args.config)
    app = create_dashboard(args.config, args.assets)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
