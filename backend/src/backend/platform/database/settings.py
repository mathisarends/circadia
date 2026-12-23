from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCAL_DB_URI_FOR_DEVELOPMENT_AND_CODEGEN = "sqlite+aiosqlite:///backend.db"


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BACKEND_", frozen=True)

    db_uri: str = _LOCAL_DB_URI_FOR_DEVELOPMENT_AND_CODEGEN
