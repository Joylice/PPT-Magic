"""
Tests for core.ui_widgets - the single widget factory API.

Both backends are exercised:
- tkinter branch: real widgets created against a withdrawn Tk root
- CustomTkinter branch: mocked ctk module, asserts mapping of params
"""
import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core.ui_widgets as uw

try:
    import tkinter as tk
    HAS_TKINTER = True
except ImportError:
    HAS_TKINTER = False


def _make_root():
    if not HAS_TKINTER:
        pytest.skip("tkinter not available")
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        pytest.skip(f"Tk display not available: {e}")
    return root


class TestTkChars:
    """Pixel -> character conversion for the tkinter fallback."""

    def test_zero_or_none(self):
        assert uw._tk_chars(None) == 1
        assert uw._tk_chars(0) == 1

    def test_rounding(self):
        assert uw._tk_chars(100) == 10
        assert uw._tk_chars(105) == 10
        assert uw._tk_chars(110) == 11
        assert uw._tk_chars(5) == 1


class TestTkBranch:
    """Real widget behavior with the tkinter fallback forced on."""

    @pytest.fixture
    def root(self):
        root = _make_root()
        yield root
        try:
            root.destroy()
        except Exception:
            pass

    @pytest.fixture
    def tk_mode(self, monkeypatch):
        monkeypatch.setattr(uw, "CTK", False)

    def test_make_button_default_style(self, root, tk_mode):
        btn = uw.make_button(root, "导入", width=100)
        assert isinstance(btn, tk.Button)
        assert btn.cget("bg") == uw.COLOR_BORDER
        assert btn.cget("fg") == uw.COLOR_TEXT
        assert btn.cget("width") == 10

    def test_make_button_colored_white_text(self, root, tk_mode):
        from core.theme import COLOR_SUCCESS
        btn = uw.make_button(root, "开始", fg=COLOR_SUCCESS, width=120)
        assert btn.cget("bg") == COLOR_SUCCESS
        assert btn.cget("fg") == "white"

    def test_make_button_disabled(self, root, tk_mode):
        btn = uw.make_button(root, "保存", disabled=True)
        assert str(btn.cget("state")) == "disabled"

    def test_make_label_styles(self, root, tk_mode):
        from core.theme import COLOR_ACCENT
        label = uw.make_label(root, "标题", fg=COLOR_ACCENT, bg=uw.COLOR_BG)
        assert label.cget("fg") == COLOR_ACCENT
        assert label.cget("bg") == uw.COLOR_BG

    def test_make_frame_transparent_falls_back(self, root, tk_mode):
        frame = uw.make_frame(root, bg="transparent")
        assert frame.cget("bg") == uw.COLOR_BG

    def test_make_text_is_tk_text(self, root, tk_mode):
        text = uw.make_text(root)
        assert isinstance(text, tk.Text)
        assert text.cget("wrap") == "word"

    def test_make_scrollbar_is_tk_scrollbar(self, root, tk_mode):
        scrollbar = uw.make_scrollbar(root, command=None)
        assert isinstance(scrollbar, tk.Scrollbar)


class TestCtkBranch:
    """The CTK mapping must be invoked with the right kwargs."""

    @pytest.fixture
    def ctk_mode(self, monkeypatch):
        mock_ctk = MagicMock()
        monkeypatch.setattr(uw, "ctk", mock_ctk)
        monkeypatch.setattr(uw, "CTK", True)
        return mock_ctk

    def test_make_button_passes_colors(self, ctk_mode):
        from core.theme import COLOR_SUCCESS, COLOR_SUCCESS_HOVER
        uw.make_button(None, "开始", fg=COLOR_SUCCESS,
                       hover=COLOR_SUCCESS_HOVER, width=120, height=32,
                       disabled=True)
        ctk_mode.CTkButton.assert_called_once()
        _, kwargs = ctk_mode.CTkButton.call_args
        assert kwargs["fg_color"] == COLOR_SUCCESS
        assert kwargs["hover_color"] == COLOR_SUCCESS_HOVER
        assert kwargs["width"] == 120
        assert kwargs["height"] == 32
        assert kwargs["state"] == "disabled"

    def test_make_frame_transparent_kept(self, ctk_mode):
        uw.make_frame(None, bg="transparent")
        _, kwargs = ctk_mode.CTkFrame.call_args
        assert kwargs["fg_color"] == "transparent"

    def test_make_entry_placeholder(self, ctk_mode):
        uw.make_entry(None, show="*", placeholder="sk-...", width=440)
        _, kwargs = ctk_mode.CTkEntry.call_args
        assert kwargs["show"] == "*"
        assert kwargs["placeholder_text"] == "sk-..."

    def test_make_optionmenu(self, ctk_mode):
        uw.make_optionmenu(None, ["a", "b"], None, width=330)
        _, kwargs = ctk_mode.CTkOptionMenu.call_args
        assert kwargs["values"] == ["a", "b"]
        assert kwargs["width"] == 330


class TestRealCtkBranch:
    """Real CustomTkinter widgets with optional args omitted.

    Guards against the NoneType-scaling crash: CTk widgets do NOT accept
    width/height=None (they multiply it internally), so factories must
    omit unset sizes instead of passing None.
    """

    @pytest.fixture
    def ctk_root(self):
        try:
            import customtkinter as ctk
        except ImportError:
            pytest.skip("customtkinter not available")
        try:
            root = ctk.CTk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"CTk display not available: {e}")
        yield root
        try:
            root.destroy()
        except Exception:
            pass

    def test_frame_without_size(self, ctk_root):
        frame = uw.make_frame(ctk_root, bg=uw.COLOR_PANEL)
        assert frame is not None

    def test_frame_with_height_only(self, ctk_root):
        frame = uw.make_frame(ctk_root, bg=uw.COLOR_PANEL, height=56)
        assert frame is not None

    def test_button_without_size(self, ctk_root):
        btn = uw.make_button(ctk_root, "导入")
        assert btn is not None

    def test_button_with_size_and_colors(self, ctk_root):
        from core.theme import COLOR_SUCCESS, COLOR_SUCCESS_HOVER
        btn = uw.make_button(ctk_root, "开始", fg=COLOR_SUCCESS,
                             hover=COLOR_SUCCESS_HOVER,
                             width=120, height=32, disabled=True)
        assert btn is not None

    def test_entry_without_width(self, ctk_root):
        entry = uw.make_entry(ctk_root)
        assert entry is not None

    def test_optionmenu_without_width(self, ctk_root):
        menu = uw.make_optionmenu(ctk_root, ["a", "b"], None)
        assert menu is not None

    def test_slider_creates(self, ctk_root):
        import tkinter as tk
        var = tk.IntVar(value=0)
        slider = uw.make_slider(ctk_root, -50, 50, var)
        assert slider is not None
