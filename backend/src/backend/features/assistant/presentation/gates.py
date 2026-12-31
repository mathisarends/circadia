from secrets import compare_digest
from typing import override

from fastapi_canon import gate
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.dependencies import get_access_token
from pydantic import SecretStr

from .errors import READ_ONLY

_CONTROL = "heating:control"


class AssistantTokens(TokenVerifier):
    def __init__(self, read: SecretStr | None, control: SecretStr | None) -> None:
        super().__init__()
        self._credentials = {
            secret.get_secret_value().encode(): scopes
            for secret, scopes in ((read, []), (control, [_CONTROL]))
            if secret is not None
        }

    @override
    async def verify_token(self, token: str) -> AccessToken | None:
        for expected, scopes in self._credentials.items():
            if compare_digest(expected, token.encode()):
                return AccessToken(token=token, client_id="assistant", scopes=scopes)
        return None


@gate(denied=READ_ONLY)
async def control_heating() -> bool:
    token = get_access_token()
    return token is not None and _CONTROL in token.scopes
