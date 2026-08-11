"""
Tests for core.theme - single source of truth for colors and fonts.
Any hardcoded UI color regressions should be caught here.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.theme import (
    COLOR_BG, COLOR_PANEL, COLOR_BORDER, COLOR_DIALOG_BG,
    COLOR_TEXT, COLOR_TEXT_BRIGHT, COLOR_TEXT_DIM, COLOR_TEXT_MUTED,
    COLOR_ACCENT, COLOR_SUCCESS, COLOR_SUCCESS_HOVER,
    COLOR_DANGER, COLOR_DANGER_HOVER, FONT_FAMILY,
)

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class TestThemeConstants:
    """Every theme constant must be defined and well-formed."""

    def test_background_colors_are_hex(self):
        for color in (COLOR_BG, COLOR_PANEL, COLOR_BORDER, COLOR_DIALOG_BG):
            assert _HEX_RE.match(color), color

    def test_text_colors_are_hex(self):
        for color in (COLOR_TEXT, COLOR_TEXT_BRIGHT, COLOR_TEXT_DIM,
                      COLOR_TEXT_MUTED):
            assert _HEX_RE.match(color), color

    def test_accent_and_state_colors_are_hex(self):
        for color in (COLOR_ACCENT, COLOR_SUCCESS, COLOR_SUCCESS_HOVER,
                      COLOR_DANGER, COLOR_DANGER_HOVER):
            assert _HEX_RE.match(color), color

    def test_success_hover_brighter_than_success(self):
        assert int(COLOR_SUCCESS_HOVER[1:], 16) > int(COLOR_SUCCESS[1:], 16)

    def test_danger_hover_brighter_than_danger(self):
        assert int(COLOR_DANGER_HOVER[1:], 16) > int(COLOR_DANGER[1:], 16)

    def test_font_family_defined(self):
        assert isinstance(FONT_FAMILY, str) and FONT_FAMILY.strip()

    def test_theme_modules_import_cleanly(self):
        """core.theme must be importable without tkinter/PIL."""
        import core.theme  # noqa: F401
