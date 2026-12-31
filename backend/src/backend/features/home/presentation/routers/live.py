from fastapi_canon import Router, WebSocket

from backend.features.home.presentation.gates import trusted_origin

from . import home, preview, simulation

router = Router(
    websocket=WebSocket("/live", requires=trusted_origin),
    include=[home.router, preview.router, simulation.router],
)
