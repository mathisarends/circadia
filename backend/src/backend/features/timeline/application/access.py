from collections.abc import Mapping
from secrets import compare_digest

from backend.features.timeline.domain import AuthenticationError, Permission


class Access:
    def __init__(self, tokens: Mapping[Permission, str]) -> None:
        self._tokens = {scope: value.encode() for scope, value in tokens.items()}

    def __call__(self, token: str) -> Permission:
        supplied = token.encode()
        for permission, expected in self._tokens.items():
            if compare_digest(expected, supplied):
                return permission
        raise AuthenticationError
