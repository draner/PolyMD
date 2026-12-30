"""Tests for pure WCAG 2.1 luminance, contrast, and dark-accent helpers."""

from __future__ import annotations

import pytest

from polymd.config import (
    accessible_ink,
    compute_accessible_dark_accent,
    contrast_ratio,
    relative_luminance,
)


class TestRelativeLuminance:
    @pytest.mark.parametrize(
        ("hex_color", "expected"),
        [
            ("#000000", 0.0),
            ("#ffffff", 1.0),
            ("#FFFFFF", 1.0),
            ("#ff0000", 0.2126),
            ("#00ff00", 0.7152),
            ("#0000ff", 0.0722),
            ("#808080", 0.2158605),
        ],
    )
    def test_known_srgb_values(self, hex_color: str, expected: float) -> None:
        assert relative_luminance(hex_color) == pytest.approx(expected, abs=1e-5)

    @pytest.mark.parametrize("bad_hex", ["", "000000", "#fff", "#12345g", "#12345678", "red"])
    def test_rejects_invalid_hex(self, bad_hex: str) -> None:
        with pytest.raises(ValueError, match="hex"):
            relative_luminance(bad_hex)


class TestContrastRatio:
    @pytest.mark.parametrize(
        ("fg", "bg", "expected"),
        [
            ("#000000", "#ffffff", 21.0),
            ("#ffffff", "#000000", 21.0),
            ("#ffffff", "#ffffff", 1.0),
            ("#000000", "#000000", 1.0),
            ("#767676", "#ffffff", 4.5421),
            ("#1e3a8a", "#ffffff", 10.358),
            ("#1e3a8a", "#1c1b18", 1.663),
        ],
    )
    def test_known_wcag_contrast_ratios(self, fg: str, bg: str, expected: float) -> None:
        assert contrast_ratio(fg, bg) == pytest.approx(expected, abs=0.01)

    def test_is_symmetric(self) -> None:
        assert contrast_ratio("#2d5a3f", "#fbfaf8") == pytest.approx(
            contrast_ratio("#fbfaf8", "#2d5a3f"), abs=1e-12
        )

    def test_rejects_invalid_inputs(self) -> None:
        with pytest.raises(ValueError, match="hex"):
            contrast_ratio("bad", "#ffffff")
        with pytest.raises(ValueError, match="hex"):
            contrast_ratio("#000000", "#xyz123")


class TestAccessibleInk:
    def test_chooses_light_ink_on_dark_backgrounds(self) -> None:
        assert accessible_ink("#1e3a8a") == "#ffffff"
        assert accessible_ink("#1c1b18") == "#ffffff"
        assert accessible_ink("#2d5a3f") == "#ffffff"

    def test_chooses_dark_ink_on_light_backgrounds(self) -> None:
        assert accessible_ink("#fbfaf8") == "#1c1917"
        assert accessible_ink("#60a5fa") == "#1c1917"
        assert accessible_ink("#fde68a") == "#1c1917"

    def test_supports_custom_dark_and_light_candidates(self) -> None:
        assert accessible_ink("#000000", dark="#111111", light="#f5f3ef") == "#f5f3ef"
        assert accessible_ink("#ffffff", dark="#111111", light="#f5f3ef") == "#111111"

    def test_rejects_invalid_hex(self) -> None:
        with pytest.raises(ValueError, match="hex"):
            accessible_ink("invalid")
        with pytest.raises(ValueError, match="hex"):
            accessible_ink("#ffffff", dark="nope")


class TestComputeAccessibleDarkAccent:
    @pytest.mark.parametrize("color", ["#60a5fa", "#6ee7b7", "#FFFFFF"])
    def test_preserves_already_accessible_colors(self, color: str) -> None:
        result = compute_accessible_dark_accent(color)
        assert result == color.lower()
        assert contrast_ratio(result, "#1c1b18") >= 4.5

    @pytest.mark.parametrize(
        "dark_accent",
        ["#1e3a8a", "#2d5a3f", "#0f766e", "#7c2d12", "#991b1b", "#000000"],
    )
    def test_lightens_dark_accents_to_wcag_aa_on_dark_card_surface(
        self, dark_accent: str
    ) -> None:
        first = compute_accessible_dark_accent(dark_accent)
        second = compute_accessible_dark_accent(dark_accent)

        assert first == second
        assert first.startswith("#") and len(first) == 7
        assert contrast_ratio(first, "#1c1b18") >= 4.5

    def test_preserves_dominant_channel_for_saturated_accents(self) -> None:
        navy = compute_accessible_dark_accent("#1e3a8a")
        forest = compute_accessible_dark_accent("#2d5a3f")
        crimson = compute_accessible_dark_accent("#991b1b")

        assert int(navy[5:7], 16) > int(navy[1:3], 16)
        assert int(forest[3:5], 16) > int(forest[1:3], 16)
        assert int(crimson[1:3], 16) > int(crimson[5:7], 16)

    def test_supports_custom_surface_and_min_ratio(self) -> None:
        result = compute_accessible_dark_accent(
            "#1e3a8a", surface="#141311", min_ratio=7.0
        )
        assert contrast_ratio(result, "#141311") >= 7.0

    def test_returns_highest_contrast_extreme_when_lightening_cannot_reach_ratio(
        self,
    ) -> None:
        result = compute_accessible_dark_accent("#808080", surface="#808080", min_ratio=10.0)
        assert result in {"#000000", "#ffffff"}

    @pytest.mark.parametrize("bad_ratio", [0.0, -1.0, 22.0])
    def test_rejects_invalid_min_ratio(self, bad_ratio: float) -> None:
        with pytest.raises(ValueError, match="min_ratio"):
            compute_accessible_dark_accent("#1e3a8a", min_ratio=bad_ratio)

    def test_rejects_invalid_hex_colors(self) -> None:
        with pytest.raises(ValueError, match="hex"):
            compute_accessible_dark_accent("navy")
        with pytest.raises(ValueError, match="hex"):
            compute_accessible_dark_accent("#1e3a8a", surface="dark")
