"""
Structural guard tests for the refactoring.

These tests pin the *boundaries* of the new module layout so a future
edit cannot silently reintroduce the old monolith patterns (CTK
branches in main.py, duplicate _sanitize_error copies, renderer code
inside the avatar widget, hardcoded UI colors).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path):
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as f:
        return f.read()


class TestMainSplit:
    """main.py must delegate UI building to the factory / dialog modules."""

    def test_no_ctk_branching(self):
        src = _read("main.py")
        assert "if CTK" not in src
        assert "ctk." not in src
        assert "import tkinter as ctk" not in src

    def test_settings_dialog_moved_out(self):
        src = _read("main.py")
        assert "class SettingsDialog" not in src
        assert "from settings_dialog import SettingsDialog" in src

    def test_build_ui_replaces_build_ctk_tk(self):
        src = _read("main.py")
        assert "def _build_ui" in src
        assert "def _build_ctk" not in src
        assert "def _build_tk" not in src

    def test_factory_imports_used(self):
        src = _read("main.py")
        for factory in ("make_root", "make_frame", "make_label",
                        "make_button", "make_scrollbar", "make_text"):
            assert factory in src


class TestWidgetFactory:
    """core/ui_widgets.py exposes the full factory API."""

    def test_all_factories_defined(self):
        src = _read("core/ui_widgets.py")
        for factory in ("make_root", "make_toplevel", "make_frame",
                        "make_label", "make_button", "make_entry",
                        "make_checkbox", "make_slider", "make_optionmenu",
                        "make_scrollbar", "make_text"):
            assert f"def {factory}" in src


class TestSharedUtils:
    """One _sanitize_error and one LibreOffice candidate list."""

    def test_utils_defines_sanitizer(self):
        src = _read("core/utils.py")
        assert "def _sanitize_error" in src
        assert "LIBREOFFICE_CANDIDATES" in src

    def test_core_modules_no_longer_define_sanitizer(self):
        for module in ("script_generator", "ppt_preview", "tts_engine",
                       "presenter"):
            src = _read(f"core/{module}.py")
            assert "def _sanitize_error" not in src, module
            assert "from core.utils import _sanitize_error" in src, module

    def test_libreoffice_candidates_imported_not_duplicated(self):
        for module in ("ppt_preview", "presenter"):
            src = _read(f"core/{module}.py")
            assert "LIBREOFFICE_CANDIDATES = " not in src, module
            assert "LIBREOFFICE_CANDIDATES" in src, module


class TestThemeExtraction:
    """Hardcoded UI colors must live only in core/theme.py."""

    def test_theme_defines_constants(self):
        src = _read("core/theme.py")
        for const in ("COLOR_BG", "COLOR_PANEL", "COLOR_BORDER",
                      "COLOR_DIALOG_BG", "COLOR_TEXT", "COLOR_TEXT_BRIGHT",
                      "COLOR_TEXT_DIM", "COLOR_TEXT_MUTED", "COLOR_ACCENT",
                      "COLOR_SUCCESS", "COLOR_SUCCESS_HOVER",
                      "COLOR_DANGER", "COLOR_DANGER_HOVER", "FONT_FAMILY"):
            assert f"{const} =" in src, const

    def test_main_and_presentation_import_theme(self):
        for rel in ("main.py", "presentation_window.py"):
            src = _read(rel)
            assert "from core.theme import" in src, rel


class TestAvatarRendererSplit:
    """Vector drawing lives in core/avatar_renderer.py, not the widget."""

    def test_renderer_class_in_own_module(self):
        src = _read("core/avatar_renderer.py")
        assert "class VectorAvatarRenderer" in src

    def test_avatar_widget_imports_renderer(self):
        src = _read("core/avatar.py")
        assert "from core.avatar_renderer import VectorAvatarRenderer" in src
        assert "class VectorAvatarRenderer" not in src
        assert "ImageDraw" not in src  # drawing moved out

    def test_settings_dialog_has_dialog_class(self):
        src = _read("settings_dialog.py")
        assert "class SettingsDialog" in src
