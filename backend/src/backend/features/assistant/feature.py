from fastapi_canon import Feature
from fastapi_canon.integrations.base import McpIntegration
from fastapi_canon.integrations.mcp import Mcp

from backend.env import EnvSettings

from .infrastructure.provider import AssistantProvider
from .presentation.gates import AssistantTokens
from .presentation.router import router

feature = Feature(name="assistant", routers=[router], providers=[AssistantProvider])


def mcp(settings: EnvSettings) -> McpIntegration:
    if settings.mcp_read_token is None and settings.mcp_control_token is None:
        return McpIntegration()
    return Mcp(
        name="Circadia",
        stateless_http=True,
        mask_error_details=True,
        auth=AssistantTokens(settings.mcp_read_token, settings.mcp_control_token),
    )
