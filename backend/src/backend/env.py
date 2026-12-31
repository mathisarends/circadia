from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BACKEND_", frozen=True, hide_input_in_errors=True
    )

    frontend_base_url: str = "http://localhost:5173"
    home_directory: Path = Path("local/simulated-home")
    live_climate: bool = False
    timeline: Path | None = None
    engine_config: Path | None = None
    mcp_read_token: SecretStr | None = Field(default=None, min_length=24)
    mcp_control_token: SecretStr | None = Field(default=None, min_length=24)
    timeline_read_token: SecretStr | None = Field(default=None, min_length=24)
    timeline_control_token: SecretStr | None = Field(default=None, min_length=24)
    timeline_people_token: SecretStr | None = Field(default=None, min_length=24)
    timeline_observe_token: SecretStr | None = Field(default=None, min_length=24)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @property
    def climate_interval_seconds(self) -> float | None:
        return 30 if self.live_climate else None

    @model_validator(mode="after")
    def separate_tokens(self) -> Self:
        credentials = (
            self.mcp_read_token,
            self.mcp_control_token,
            self.timeline_read_token,
            self.timeline_control_token,
            self.timeline_people_token,
            self.timeline_observe_token,
        )
        tokens = [secret for secret in credentials if secret is not None]
        if len(set(tokens)) != len(tokens):
            raise ValueError("Use a different token for each permission")
        return self

    @field_validator("frontend_base_url")
    @classmethod
    def validate_frontend_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("Frontend URL must start with http:// or https://")
        return value.rstrip("/")
