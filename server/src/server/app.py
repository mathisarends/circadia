from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi_canon import APIRouter, Composition, ErrorOptions, Feature
from fastapi_canon.integrations.websockets import WebSocketChannel

from server.features.simulation.feature import feature as simulation
from server.features.simulation.presentation.errors import invalid_scenario
from server.features.simulation.presentation.router import router as simulation_router
from server.features.simulation.presentation.rpc import channel as preview
from server.infrastructure.di import ApiOptions, Services, follow_home
from server.presentation import floorplan, history, home, rooms
from server.presentation.contracts import Health

SESSION_PATH = "/api/session"


def create_app(options: ApiOptions | None = None) -> FastAPI:
    """Build the app. Nothing is read or connected until it starts."""
    options = options if options is not None else ApiOptions()
    session = WebSocketChannel()
    for channel in (
        home.channel,
        floorplan.channel,
        rooms.channel,
        preview,
        history.channel,
    ):
        session.include_channel(channel)
    router = APIRouter(prefix="/api")
    router.include_channel(session, path=SESSION_PATH.removeprefix("/api"))
    router.add_api_route("/health", _health, methods=["GET"], operation_id="health")
    feature = Feature(
        name="home", routers=[router], providers=[Services(options)], lifespan=follow_home
    )
    composition = Composition(features=[feature, simulation])
    app = composition.build(FastAPI(title="Circadia"))
    if options.assets is not None:
        app.mount("/", StaticFiles(directory=options.assets, html=True), name="dashboard")
    return app


def create_dashboard(config: Path, assets: Path) -> FastAPI:
    app = FastAPI(
        title="Circadia",
        openapi_url=None,
        exception_handlers={RequestValidationError: invalid_scenario},
    )
    options = ApiOptions(config=config, assets=assets, offline=True)
    dashboard = Feature(
        name="dashboard", routers=(simulation_router,), providers=(Services(options),)
    )
    composition = Composition(
        features=(dashboard, simulation),
        router_factory=lambda: APIRouter(prefix="/api"),
        errors=ErrorOptions(include_validation_error=False),
    )
    composition.build(app)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(assets / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/assets", StaticFiles(directory=assets / "assets"))
    return app


async def _health() -> Health:
    """Answer while the server runs, whatever the state of Hue and MQTT."""
    return Health()
