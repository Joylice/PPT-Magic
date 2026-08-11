"""
Tests for core.avatar_renderer - the layered procedural avatar painter.

The renderer is pure PIL (no tkinter), so every parameter combination
can be exercised headlessly.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.avatar_renderer import VectorAvatarRenderer


class TestVectorRendererBasics:
    """Frame output shape/type and palette constants."""

    def setup_method(self):
        self.renderer = VectorAvatarRenderer()

    def test_draw_returns_rgba_image(self):
        img = self.renderer.draw(200, {})
        assert img.mode == "RGBA"
        assert img.size == (200, 200)

    def test_draw_at_other_sizes(self):
        for size in (100, 220, 400):
            img = self.renderer.draw(size, {})
            assert img.size == (size, size)

    def test_palette_constants(self):
        assert self.renderer.NAVY == (26, 58, 111, 255)
        assert self.renderer.ORANGE == (255, 140, 0, 255)
        assert self.renderer.WHITE == (255, 255, 255, 255)


class TestVectorRendererParams:
    """Every animation parameter must render without error."""

    def setup_method(self):
        self.renderer = VectorAvatarRenderer()

    @pytest.mark.parametrize("key,value", [
        ("tilt", -10), ("tilt", 10),
        ("bob", 3), ("bob", -3),
        ("sway", 4), ("sway", -4),
        ("blink", 0), ("blink", 0.5), ("blink", 1.0),
        ("gaze_x", 2), ("gaze_y", 2),
        ("brow", 1),
        ("mouth", 0), ("mouth", 0.5), ("mouth", 1.0),
        ("wave", 30), ("wave", -20),
        ("hand_wave", 15),
        ("swing", 10), ("pump", 1),
    ])
    def test_single_param_renders(self, key, value):
        img = self.renderer.draw(200, {key: value})
        assert img.size == (200, 200)

    def test_all_params_combined(self):
        p = {"tilt": 5, "bob": 2, "sway": 1, "blink": 0.3,
             "gaze_x": 1, "gaze_y": 1, "brow": 0.5, "mouth": 0.7,
             "wave": 20, "hand_wave": 10, "swing": 8, "pump": 0.5}
        img = self.renderer.draw(220, p)
        assert img.size == (220, 220)

    def test_clamped_blink_and_mouth(self):
        # out-of-range values must not raise
        img = self.renderer.draw(200, {"blink": 5, "mouth": -3})
        assert img.size == (200, 200)

    def test_renderer_has_no_tkinter_dependency(self):
        """The module must not import tkinter/customtkinter."""
        import core.avatar_renderer as mod
        src = open(mod.__file__, encoding="utf-8").read()
        assert "import tkinter" not in src
        assert "import customtkinter" not in src
