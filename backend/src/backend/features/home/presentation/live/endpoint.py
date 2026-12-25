from fastapi_canon import WebSocket

from . import home, preview
from .origin import trusted_origin

socket = WebSocket(
    "/live", namespaces=[home.namespace, preview.namespace], requires=trusted_origin
)
