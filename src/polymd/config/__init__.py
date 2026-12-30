"""PolyMD configuration schemas, loaders, runtime settings, and path guards."""

from polymd.config.exceptions import (
    ConfigError,
    ConfigFileNotFoundError,
    ConfigParseError,
    ConfigValidationError,
    PathTraversalError,
)
from polymd.config.paths import resolve_safe_path, validate_relative_path
from polymd.config.platform import (
    HEX_COLOR_PATTERN,
    SESSION_ID_PATTERN,
    SLUG_PATTERN,
    AccessMode,
    CourseAccessConfig,
    CourseEntry,
    CourseSource,
    GitCourseSource,
    Language,
    LocalCourseSource,
    PlatformConfig,
    PolymdConfig,
    load_platform_config,
)
from polymd.config.settings import (
    EnvName,
    RuntimeSettings,
    build_default_database_url,
    load_settings,
    resolve_env_secret,
)

__all__ = [
    "HEX_COLOR_PATTERN",
    "SESSION_ID_PATTERN",
    "SLUG_PATTERN",
    "AccessMode",
    "ConfigError",
    "ConfigFileNotFoundError",
    "ConfigParseError",
    "ConfigValidationError",
    "CourseAccessConfig",
    "CourseEntry",
    "CourseSource",
    "EnvName",
    "GitCourseSource",
    "Language",
    "LocalCourseSource",
    "PathTraversalError",
    "PlatformConfig",
    "PolymdConfig",
    "RuntimeSettings",
    "build_default_database_url",
    "load_platform_config",
    "load_settings",
    "resolve_env_secret",
    "resolve_safe_path",
    "validate_relative_path",
]
