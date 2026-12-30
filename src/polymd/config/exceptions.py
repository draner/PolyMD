"""Custom exception hierarchy for PolyMD configuration loading and path safety."""


class ConfigError(Exception):
    """Base error for configuration loading and validation failures."""


class ConfigFileNotFoundError(ConfigError):
    """Raised when polymd.yaml or course.yaml does not exist."""


class ConfigParseError(ConfigError):
    """Raised when YAML is malformed or root is not a mapping."""


class ConfigValidationError(ConfigError):
    """Raised when Pydantic validation fails for config or manifest."""


class PathTraversalError(ConfigError):
    """Raised when a relative path or symlink escapes its trusted root."""
