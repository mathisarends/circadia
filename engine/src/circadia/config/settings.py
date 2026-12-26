from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class TimelineSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CIRCADIA_", frozen=True)

    timeline: Path | None = None
    publish_events: bool = False
    keep_days: int = Field(default=30, ge=1, le=3650)
    motion_seconds: int = Field(default=60, gt=0, le=86400)


class MqttSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MQTT_", frozen=True, hide_input_in_errors=True
    )

    host: str = "localhost"
    port: int = Field(default=1883, ge=1, le=65535)
    username: str
    password: SecretStr


class HueSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HUE_", frozen=True, hide_input_in_errors=True
    )

    bridge_ip: Annotated[str, Field(min_length=1)]
    app_key: Annotated[SecretStr, Field(min_length=1)]


class FritzSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FRITZ_", frozen=True, hide_input_in_errors=True
    )

    host: str = Field(default="fritz.box", min_length=1)
    username: Annotated[str, Field(min_length=1)]
    password: Annotated[SecretStr, Field(min_length=1)]
