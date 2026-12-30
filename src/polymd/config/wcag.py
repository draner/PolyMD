"""Pure WCAG 2.1 relative luminance, contrast ratio, and dark-accent helpers."""

from __future__ import annotations

import colorsys
import re

from polymd.config.platform import HEX_COLOR_PATTERN

_HEX_COLOR_RE = re.compile(HEX_COLOR_PATTERN)


def _parse_hex_rgb(hex_color: str) -> tuple[int, int, int]:
    if not _HEX_COLOR_RE.fullmatch(hex_color):
        raise ValueError(
            f"Invalid hex color {hex_color!r}; must match {HEX_COLOR_PATTERN}."
        )
    return (
        int(hex_color[1:3], 16),
        int(hex_color[3:5], 16),
        int(hex_color[5:7], 16),
    )


def _linearize_channel(channel_byte: int) -> float:
    srgb = channel_byte / 255.0
    if srgb <= 0.04045:
        return srgb / 12.92
    return float(((srgb + 0.055) / 1.055) ** 2.4)


def relative_luminance(hex_color: str) -> float:
    """Return the WCAG 2.1 relative luminance (0.0 to 1.0) for a 6-digit ``#RRGGBB`` color."""
    r, g, b = _parse_hex_rgb(hex_color)
    return (
        0.2126 * _linearize_channel(r)
        + 0.7152 * _linearize_channel(g)
        + 0.0722 * _linearize_channel(b)
    )


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Return the WCAG 2.1 contrast ratio (1.0 to 21.0) between two ``#RRGGBB`` colors."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def accessible_ink(
    bg_hex: str,
    *,
    dark: str = "#1c1917",
    light: str = "#ffffff",
) -> str:
    """Return whichever of ``dark`` or ``light`` achieves higher contrast on ``bg_hex``."""
    dark_ratio = contrast_ratio(dark, bg_hex)
    light_ratio = contrast_ratio(light, bg_hex)
    return dark if dark_ratio >= light_ratio else light


def compute_accessible_dark_accent(
    hex_color: str,
    *,
    surface: str = "#1c1b18",
    min_ratio: float = 4.5,
) -> str:
    """Return a deterministic dark-mode ``#rrggbb`` accent meeting WCAG AA contrast.

    If ``hex_color`` already achieves ``contrast_ratio >= min_ratio`` against
    ``surface``, returns ``hex_color.lower()`` unchanged. Otherwise increases
    HSL lightness monotonically toward white while preserving hue until the
    target ratio is reached. If lightening alone cannot reach ``min_ratio``
    (e.g., on a mid-gray or light surface), returns whichever of ``#ffffff``
    or ``#000000`` has higher contrast against ``surface``.
    """
    if not (0.0 < min_ratio <= 21.0):
        raise ValueError(
            f"Invalid min_ratio {min_ratio!r}; must be in the range (0, 21]."
        )

    r, g, b = _parse_hex_rgb(hex_color)
    _parse_hex_rgb(surface)

    normalized = hex_color.lower()
    if contrast_ratio(normalized, surface) >= min_ratio:
        return normalized

    hue, lightness, saturation = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    steps = 200
    for step in range(1, steps + 1):
        candidate_l = lightness + (1.0 - lightness) * (step / steps)
        cr, cg, cb = colorsys.hls_to_rgb(hue, candidate_l, saturation)
        candidate = f"#{round(cr * 255):02x}{round(cg * 255):02x}{round(cb * 255):02x}"
        if contrast_ratio(candidate, surface) >= min_ratio:
            return candidate

    return accessible_ink(surface, dark="#000000", light="#ffffff")
