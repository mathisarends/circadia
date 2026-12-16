"""Assemble the API: one WebSocket session for the screens, and a little HTTP."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi_canon import APIRouter, Composition, Feature
from fastapi_canon.integrations.websockets import RpcChannel

from circadia_server.api import floorplan, history, home, preview, rooms
from circadia_server.api.contracts import Health
from circadia_server.api.services import ApiOptions, Services, follow_home

SESSION_PATH = "/api/session"


def create_app(options: ApiOptions | None = None) -> FastAPI:
    """Build the app. Nothing is read or connected until it starts."""
    options = options if options is not None else ApiOptions()
    session = RpcChannel()
    for channel in (
        home.channel,
        floorplan.channel,
        rooms.channel,
        preview.channel,
        history.channel,
    ):
        session.include_channel(channel)
    router = APIRouter(prefix="/api")
    router.include_channel(session, path=SESSION_PATH.removeprefix("/api"))
    router.add_api_route("/health", _health, methods=["GET"], operation_id="health")
    feature = Feature(
        name="home", routers=[router], providers=[Services(options)], lifespan=follow_home
    )
    composition = Composition(features=[feature])
    app = composition.build(FastAPI(title="Circadia"))
    if options.assets is not None:
        app.mount("/", StaticFiles(directory=options.assets, html=True), name="dashboard")
    return app


async def _health() -> Health:
    """Answer while the server runs, whatever the state of Hue and MQTT."""
    return Health()
