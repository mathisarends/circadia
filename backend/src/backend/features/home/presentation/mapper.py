from pydantic import TypeAdapter

from backend.features.home.domain import Home
from backend.features.home.presentation.schema import HomeSchema

_HOME_ADAPTER = TypeAdapter(Home)


def to_home(body: HomeSchema) -> Home:
    return _HOME_ADAPTER.validate_python(body.model_dump())


def to_home_schema(home: Home) -> HomeSchema:
    return HomeSchema.model_validate(home)
