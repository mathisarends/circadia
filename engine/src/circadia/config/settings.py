"""Connection settings from the environment."""

from typing import Annotated

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class MqttSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MQTT_", frozen=True, hide_input_in_errors=True)

    host: str = "localhost"
    port: int = Field(default=1883, ge=1, le=65535)
    username: str
    password: SecretStr


class HueSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HUE_", frozen=True, hide_input_in_errors=True)

    bridge_ip: Annotated[str, Field(min_length=1)]
    app_key: Annotated[SecretStr, Field(min_length=1)]
