from pathlib import Path

from fastapi_canon.integrations.database import AlembicMigrations, Database

from backend.platform.database.settings import DatabaseSettings

_MIGRATIONS_DIRECTORY = Path(__file__).resolve().parents[4] / "migrations"


def create_database(settings: DatabaseSettings) -> Database:
    return Database(
        url=settings.db_uri, migrations=AlembicMigrations(directory=_MIGRATIONS_DIRECTORY)
    )
