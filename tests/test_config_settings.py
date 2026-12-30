"""Tests for runtime environment settings, secret lookup, and default DB URL builder."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from polymd.config.exceptions import ConfigValidationError
from polymd.config.settings import (
    build_default_database_url,
    load_settings,
    resolve_env_secret,
)

_ALL_ENV_VARS = (
    "POLYMD_CONFIG",
    "POLYMD_ADMIN_KEY",
    "AUTH_SECRET_KEY",
    "DATABASE_URL",
    "COOKIE_SECURE",
    "ENV",
    "HOST",
    "PORT",
)


@pytest.fixture(autouse=True)
def _clean_polymd_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in _ALL_ENV_VARS:
        monkeypatch.delenv(var, raising=False)


class TestLoadSettings:
    def test_defaults_when_env_is_unset(self) -> None:
        settings = load_settings()

        assert settings.polymd_config == Path("./polymd.yaml")
        assert settings.polymd_admin_key is None
        assert settings.auth_secret_key is None
        assert settings.database_url is None
        assert settings.cookie_secure is False
        assert settings.env == "development"
        assert settings.host == "0.0.0.0"
        assert settings.port == 8000

    def test_honors_all_environment_variable_overrides(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("POLYMD_CONFIG", "/etc/polymd/polymd.yaml")
        monkeypatch.setenv("POLYMD_ADMIN_KEY", "super-admin-pass")
        monkeypatch.setenv("AUTH_SECRET_KEY", "a" * 32)
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db:5432/polymd")
        monkeypatch.setenv("COOKIE_SECURE", "true")
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("HOST", "127.0.0.1")
        monkeypatch.setenv("PORT", "9000")

        settings = load_settings()

        assert settings.polymd_config == Path("/etc/polymd/polymd.yaml")
        assert settings.polymd_admin_key == "super-admin-pass"
        assert settings.auth_secret_key == "a" * 32
        assert settings.database_url == "postgresql+psycopg://u:p@db:5432/polymd"
        assert settings.cookie_secure is True
        assert settings.env == "production"
        assert settings.host == "127.0.0.1"
        assert settings.port == 9000

    @pytest.mark.parametrize("bad_env", ["staging", "prod", ""])
    def test_rejects_invalid_env(self, monkeypatch: pytest.MonkeyPatch, bad_env: str) -> None:
        monkeypatch.setenv("ENV", bad_env)
        with pytest.raises(ConfigValidationError):
            load_settings()

    @pytest.mark.parametrize("bad_port", ["0", "65536", "-1", "not-a-port"])
    def test_rejects_invalid_port(self, monkeypatch: pytest.MonkeyPatch, bad_port: str) -> None:
        monkeypatch.setenv("PORT", bad_port)
        with pytest.raises(ConfigValidationError):
            load_settings()


class TestResolveEnvSecret:
    def test_returns_none_when_var_name_is_none_or_unset(self) -> None:
        assert resolve_env_secret(None, environ={}) is None
        assert resolve_env_secret("MISSING_SECRET", environ={}) is None
        assert resolve_env_secret("EMPTY_SECRET", environ={"EMPTY_SECRET": ""}) is None
        assert resolve_env_secret("BLANK_SECRET", environ={"BLANK_SECRET": "   \t"}) is None

    def test_returns_secret_value_without_logging_it(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        secret = "ultra-sensitive-token-value-98765"
        with caplog.at_level(logging.DEBUG):
            value = resolve_env_secret("MY_TOKEN", environ={"MY_TOKEN": secret})

        assert value == secret
        assert secret not in caplog.text

    def test_reads_from_process_environ_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("POLYMD_TEST_SECRET", "from-os-env")
        assert resolve_env_secret("POLYMD_TEST_SECRET") == "from-os-env"

    def test_required_raises_naming_var_but_not_value(self) -> None:
        with pytest.raises(ConfigValidationError, match="MISSING_REQ"):
            resolve_env_secret("MISSING_REQ", required=True, environ={})

        with pytest.raises(ConfigValidationError, match="BLANK_REQ"):
            resolve_env_secret("BLANK_REQ", required=True, environ={"BLANK_REQ": "   "})

        with pytest.raises(ConfigValidationError):
            resolve_env_secret(None, required=True, environ={})

    @pytest.mark.parametrize("bad_name", ["", "   "])
    def test_rejects_blank_env_var_name(self, bad_name: str) -> None:
        with pytest.raises(ConfigValidationError):
            resolve_env_secret(bad_name, environ={})


class TestBuildDefaultDatabaseUrl:
    def test_builds_portable_sqlite_url_from_data_dir(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "data_persist"
        url = build_default_database_url(data_dir)

        expected_path = (data_dir.resolve() / "polymd.db").as_posix()
        assert url == f"sqlite:///{expected_path}"
        assert "\\" not in url

    def test_accepts_string_data_dir(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "nested" / "db dir"
        url = build_default_database_url(str(data_dir))

        assert url.startswith("sqlite:///")
        assert url.endswith("/polymd.db")
        assert "\\" not in url
