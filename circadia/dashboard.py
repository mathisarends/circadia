"""Local, read-only browser for the offline lighting simulation."""

import argparse
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from aiohttp import web
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from circadia.config import Config, load
from circadia.replay import simulate_home

__all__ = ["dashboard"]


def dashboard(config: Config, assets: Path) -> web.Application:
    """Serve the built application and simulate visits with no live connections."""
    zone = ZoneInfo(config.timezone)
    phase_at = config.phase_clock()

    async def index(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(assets / "index.html", headers={"Cache-Control": "no-cache"})

    async def simulation(request: web.Request) -> web.Response:
        try:
            query = _Scenario.model_validate(dict(request.query))
        except ValidationError as exc:
            raise web.HTTPBadRequest(text="Invalid simulation parameters") from exc
        day = query.day if query.day is not None else datetime.now(zone).date()
        at = time(*divmod(query.minute, 60))
        rooms = await simulate_home(config, day, at, query.lux, occupied=query.occupied)
        return web.json_response(
            {
                "day": day.isoformat(),
                "phase": phase_at(datetime.combine(day, at, tzinfo=zone)),
                "timezone": config.timezone,
                "rooms": rooms,
            },
            headers={"Cache-Control": "no-store"},
        )

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/api/simulation", simulation)
    app.router.add_static("/assets", assets / "assets")
    return app


class _Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date | None = Field(default=None, ge=date(1900, 1, 1), le=date(2100, 12, 31))
    minute: int = Field(ge=0, lt=24 * 60)
    lux: float = Field(ge=0, allow_inf_nan=False)
    occupied: bool


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/preview/circadia.yaml"))
    parser.add_argument("--assets", type=Path, default=Path("dashboard/dist"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not (args.assets / "index.html").is_file():
        parser.error("Build the dashboard first with npm --prefix dashboard run build")
    web.run_app(dashboard(load(args.config), args.assets), host=args.host, port=args.port)


if __name__ == "__main__":
    _main()
