"""Runtime environment settings, secret lookup, and default database URL helper."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from polymd.config.exceptions import ConfigValidationError

EnvName = Literal["development", "production"]


class RuntimeSettings(BaseSettings):
    """Platform runtime settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore", populate_by_name=True)

    polymd_config: Path = Field(default=Path("./polymd.yaml"), validation_alias="POLYMD_CONFIG")
    polymd_admin_key: str | None = Field(default=None, validation_alias="POLYMD_ADMIN_KEY")
    auth_secret_key: str | None = Field(default=None, validation_alias="AUTH_SECRET_KEY")
    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")
    cookie_secure: bool = Field(default=False, validation_alias="COOKIE_SECURE")
    env: EnvName = Field(default="development", validation_alias="ENV")
    host: str = Field(default="0.0.0.0", validation_alias="HOST")
    port: int = Field(default=8000, ge=1, le=65535, validation_alias="PORT")


def load_settings() -> RuntimeSettings:
    """Load and validate runtime settings from the current process environment."""
    try:
        return RuntimeSettings()
    except ValidationError as exc:
        raise ConfigValidationError(f"Invalid runtime environment settings: {exc}") from exc


def resolve_env_secret(
    env_var_name: str | None,
    *,
    required: bool = False,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """Look up a secret value from ``environ`` (default ``os.environ``) without logging it.

    Returns ``None`` if ``env_var_name`` is ``None`` or the referenced variable is
    unset, empty, or whitespace-only (unless ``required=True``, in which case a
    ``ConfigValidationError`` naming the variable — never its value — is raised).
    """
    if env_var_name is None:
        if required:
            raise ConfigValidationError("Required secret environment variable name is missing.")
        return None

    name = env_var_name.strip()
    if not name:
        raise ConfigValidationError("Secret environment variable name must not be blank.")

    source = os.environ if environ is None else environ
    value = source.get(name)
    if value is None or not value.strip():
        if required:
            raise ConfigValidationError(
                f"Required secret environment variable '{name}' is not set or is empty."
            )
        return None

    return value


def build_default_database_url(data_dir: str | Path) -> str:
    """Build a portable SQLAlchemy SQLite URL: ``sqlite:///<abs_posix_path>/polymd.db``."""
    db_path = Path(data_dir).resolve() / "polymd.db"
    return f"sqlite:///{db_path.as_posix()}"
