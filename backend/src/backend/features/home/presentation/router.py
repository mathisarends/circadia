from fastapi_canon import Router, WebSocket

from . import home, preview, simulation
from .origin import trusted_origin

router = Router(
    websocket=WebSocket("/live", requires=trusted_origin),
    include=[home.router, preview.router, simulation.router],
)
