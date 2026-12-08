"""Validated process configuration; never render rejected environment values."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INSYNC_",
        env_file=ENV_FILE,
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )
    environment: Literal["development", "test", "production"]
    # Temporary real-time state (issue #20 proof, development only). Not a system of record.
    redis_url: str = "redis://127.0.0.1:6379/0"
    # PostgreSQL connection for migrations and database access (issue #16). Optional so
    # the HTTP foundation still starts without a database; secret because it can carry
    # a password.
    database_url: SecretStr | None = None
    # Model gateway (issue #18). Names approved in P0-07 S17, without the INSYNC_
    # prefix; the key lives in the Windows User environment, never in a project file.
    # Without a key the app still starts and LLM features report "not configured".
    openrouter_api_key: SecretStr | None = Field(
        default=None, validation_alias="OPENROUTER_API_KEY"
    )
    # Second text gateway (P0-07 section 10, approved 8 Dec 2026); same rules.
    groq_api_key: SecretStr | None = Field(
        default=None, validation_alias="GROQ_API_KEY"
    )
    embedding_model: str = Field(
        default="nvidia/nemotron-3.5-embed-1b:free", validation_alias="EMBEDDING_MODEL"
    )
    # Non-secret route registry; defaults to backend/config/model_routes.toml.
    llm_routes_file: Path | None = None
    # Supabase Auth (issue #21). Tokens are verified locally against the project's
    # published signing keys at <url>/auth/v1/.well-known/jwks.json. Without a URL
    # the app starts, and signed-in endpoints answer 503 auth_unavailable.
    supabase_url: str | None = None
    # Only for projects still signing with the legacy shared secret (HS256).
    supabase_jwt_secret: SecretStr | None = None
    # Server-side only: used by the seed-teacher command, never by request handling
    # and never sent to the browser.
    supabase_service_role_key: SecretStr | None = None
    # Background worker (issue #19): runs submitted jobs inside this process when
    # a database is configured and workflows are registered. Turn it off for a
    # process that should only serve requests.
    worker_enabled: bool = True


class ConfigurationError(RuntimeError):
    """Safe to report at startup; includes field names, never input values."""


def _env_name(location: str) -> str:
    # Aliased fields (OPENROUTER_API_KEY, GROQ_API_KEY, EMBEDDING_MODEL) report
    # their own name.
    return location if location.isupper() else "INSYNC_" + location.upper()


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        fields = sorted({_env_name(str(item["loc"][0])) for item in error.errors()})
        raise ConfigurationError(
            "Missing or invalid configuration: " + ", ".join(fields)
        ) from None
