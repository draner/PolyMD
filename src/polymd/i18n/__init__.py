"""Lightweight FR/EN internationalization catalog loader and lookup helpers."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml

SUPPORTED_LANGUAGES: tuple[str, ...] = ("en", "fr")
_CATALOG_DIR = Path(__file__).resolve().parent


def supported_languages() -> tuple[str, ...]:
    """Return the supported UI language codes."""
    return SUPPORTED_LANGUAGES


@cache
def load_catalog(lang: str) -> dict[str, Any]:
    """Load and cache the YAML translation catalog for ``lang``.

    Raises ``ValueError`` if ``lang`` is not supported.
    """
    normalized = lang.strip().lower()
    if normalized not in SUPPORTED_LANGUAGES:
        raise ValueError(
            f"Unsupported language {lang!r}. Expected one of: {', '.join(SUPPORTED_LANGUAGES)}."
        )
    catalog_path = _CATALOG_DIR / f"{normalized}.yaml"
    data = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"Catalog {catalog_path.name} must have a YAML mapping at its root.")
    return data


def _lookup(catalog: dict[str, Any], key: str) -> str | None:
    node: Any = catalog
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, str) else None


def t(lang: str, key: str, **params: object) -> str:
    """Look up a dotted translation ``key`` in ``lang`` with fallback to ``en`` then ``key``."""
    normalized = lang.strip().lower() if isinstance(lang, str) else "en"
    value: str | None = None
    if normalized in SUPPORTED_LANGUAGES:
        value = _lookup(load_catalog(normalized), key)
    if value is None:
        value = _lookup(load_catalog("en"), key)
    if value is None:
        return key
    if params:
        return value.format(**params)
    return value


__all__ = ["SUPPORTED_LANGUAGES", "load_catalog", "supported_languages", "t"]
