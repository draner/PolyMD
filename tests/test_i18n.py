"""Tests for FR/EN i18n catalog loading, key parity, and translation lookup."""

from __future__ import annotations

from typing import Any

import pytest

from polymd.i18n import load_catalog, supported_languages, t


def _flatten_keys(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(_flatten_keys(value, full_key))
        else:
            flat[full_key] = value
    return flat


def test_supported_languages_are_en_and_fr() -> None:
    assert supported_languages() == ("en", "fr")


def test_en_and_fr_catalogs_have_identical_keys_and_non_empty_strings() -> None:
    en_flat = _flatten_keys(load_catalog("en"))
    fr_flat = _flatten_keys(load_catalog("fr"))

    assert en_flat, "English catalog must not be empty"
    assert set(en_flat.keys()) == set(fr_flat.keys()), (
        f"Key mismatch: en_only={sorted(set(en_flat) - set(fr_flat))}, "
        f"fr_only={sorted(set(fr_flat) - set(en_flat))}"
    )

    for key, value in en_flat.items():
        assert isinstance(value, str) and value.strip(), f"en:{key} must be a non-empty string"
    for key, value in fr_flat.items():
        assert isinstance(value, str) and value.strip(), f"fr:{key} must be a non-empty string"

    required_namespaces = {
        "common",
        "nav",
        "a11y",
        "catalog",
        "auth",
        "course",
        "session",
        "slides",
        "lab",
        "quiz",
        "resources",
        "assessments",
        "reports",
        "admin",
        "errors",
    }
    en_top_keys = set(load_catalog("en").keys())
    assert required_namespaces.issubset(en_top_keys)


def test_translate_supports_lookup_interpolation_and_fallbacks() -> None:
    assert t("en", "session.badge", index=1) == "Session 1"
    assert t("fr", "session.badge", index=1) == "Séance 1"
    assert t("en", "missing.translation.key") == "missing.translation.key"
    assert t("de", "session.badge", index=2) == "Session 2"


def test_load_catalog_rejects_unsupported_language() -> None:
    with pytest.raises(ValueError, match="Unsupported language"):
        load_catalog("es")
