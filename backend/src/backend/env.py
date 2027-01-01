from pathlib import Path
from typing import Literal, Self

from dishka import Provider, Scope, provide
from fastapi_canon import Feature
from fastapi_canon.integrations.settings import Settings
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import SettingsConfigDict


class EnvSettings(Settings):
    model_config = SettingsConfigDict(env_prefix="BACKEND_", frozen=True)

    frontend_base_url: str = Field(
        default="http://localhost:5173",
        description="The only origin a browser may connect from",
    )
    home_directory: Path = Field(
        default=Path("local/simulated-home"),
        description=(
            "Files of the home, by default local/simulated-home in the current folder"
        ),
    )
    live_climate: bool = Field(
        default=False,
        description="Read climate from the running engine. Needs its home and MQTT_*.",
    )
    timeline: Path | None = Field(
        default=None, description="Recording to serve, the engine's CIRCADIA_TIMELINE"
    )
    engine_config: Path | None = Field(
        default=None,
        description="YAML file of the engine for room commands. Needs MQTT_*.",
    )
    timeline_read_token: SecretStr | None = Field(
        default=None, min_length=24, description="Grants reading rooms and events"
    )
    timeline_control_token: SecretStr | None = Field(
        default=None, min_length=24, description="Grants sending room commands"
    )
    timeline_people_token: SecretStr | None = Field(
        default=None, min_length=24, description="Grants reading who was where"
    )
    timeline_observe_token: SecretStr | None = Field(
        default=None, min_length=24, description="Grants reporting recognized speakers"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", description="DEBUG, INFO (default), WARNING, ERROR or CRITICAL"
    )

    @property
    def climate_interval_seconds(self) -> float | None:
        return 30 if self.live_climate else None

    @model_validator(mode="after")
    def separate_tokens(self) -> Self:
        credentials = (
            self.timeline_read_token,
            self.timeline_control_token,
            self.timeline_people_token,
            self.timeline_observe_token,
        )
        tokens = [secret for secret in credentials if secret is not None]
        if len(set(tokens)) != len(tokens):
            raise ValueError("Use a different token for each timeline permission")
        return self

    @field_validator("frontend_base_url")
    @classmethod
    def validate_frontend_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("Frontend URL must start with http:// or https://")
        return value.rstrip("/")


class EnvProvider(Provider):
    @provide(scope=Scope.APP)
    def settings(self) -> EnvSettings:
        return EnvSettings()


feature = Feature(name="settings", providers=[EnvProvider])
