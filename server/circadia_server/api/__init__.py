"""The API that screens use to watch and arrange the home.

One WebSocket session at /api/session carries everything: `home.snapshot` reads the
whole home, `home.changed` sends every change after it with the next number, and
`floorplan`, `rooms` and `preview` change or try out what the screens show.
"""

from circadia_server.api.app import SESSION_PATH, create_app
from circadia_server.api.services import ApiOptions

__all__ = ["SESSION_PATH", "ApiOptions", "create_app"]
