from pydantic import JsonValue
from sqlalchemy import JSON
from sqlmodel import Field, SQLModel


class HomeRow(SQLModel, table=True):
    __tablename__ = "homes"

    id: int = Field(primary_key=True)
    layout: dict[str, JsonValue] = Field(sa_type=JSON)
