from collections.abc import Mapping
from secrets import compare_digest

from backend.features.timeline.domain import AccessDeniedError, Permission


class Access:
    def __init__(self, tokens: Mapping[Permission, str]) -> None:
        self._tokens = {scope: value.encode() for scope, value in tokens.items()}

    def __call__(self, token: str, permission: Permission) -> None:
        expected = self._tokens.get(permission)
        if not expected or not compare_digest(expected, token.encode()):
            raise AccessDeniedError
