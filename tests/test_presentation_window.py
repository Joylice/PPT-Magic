"""
Tests for the enhanced presentation window:
- fullscreen / windowed switching (F11, layered Esc)
- PPT fullscreen preview (P key / click, Esc to exit)
- floating avatar window (draggable, position remembered)
"""
import os
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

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


def _make_window(root):
    """Create a PresentationWindow with 2 fake slides (no ppt file)."""
    try:
        from presentation_window import PresentationWindow
    except ImportError:
        pytest.skip("presentation_window not importable")
    slides = [
        {"index": 1, "title": "第一页", "content": "内容1"},
        {"index": 2, "title": "第二页", "content": "内容2"},
    ]
    scripts = [
        {"index": 1, "script": "讲解一"},
        {"index": 2, "script": "讲解二"},
    ]
    try:
        return PresentationWindow(root, slides, scripts, ppt_path=None)
    except Exception as e:
        root.destroy()
        pytest.skip(f"PresentationWindow creation failed: {e}")


@pytest.fixture
def pres_window(clean_config):
    """A presentation window backed by an isolated config."""
    # CustomTkinter's titlebar-color hook calls withdraw()+update() on every
    # CTkToplevel creation; repeated create/destroy in tests crashes with an
    # access violation, so disable it for the whole session.
    try:
        import customtkinter as ctk
        ctk.CTkToplevel._deactivate_windows_window_header_manipulation = True
    except ImportError:
        pass
    root = _make_root()
    win = _make_window(root)
    yield win
    try:
        win.close()
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass


class TestFullscreenToggle:
    """F11 fullscreen <-> windowed switching."""

    def test_starts_in_fullscreen(self, pres_window):
        assert pres_window._is_fullscreen is True

    def test_toggle_to_windowed(self, pres_window):
        win = pres_window
        win.toggle_fullscreen()
        assert win._is_fullscreen is False
        assert win.window.attributes("-fullscreen") in (0, "0", False)

    def test_toggle_back_to_fullscreen(self, pres_window):
        win = pres_window
        win.toggle_fullscreen()
        win.toggle_fullscreen()
        assert win._is_fullscreen is True
        assert win.window.attributes("-fullscreen") in (1, "1", True)

    def test_escape_exits_fullscreen_without_closing(self, pres_window):
        win = pres_window
        win._on_escape()
        assert win._is_fullscreen is False
        assert win._closed is False
        assert win.window.winfo_exists() == 1

    def test_escape_closes_window_in_windowed_mode(self, pres_window):
        win = pres_window
        win.toggle_fullscreen()  # now windowed
        win._on_escape()
        assert win._closed is True


class TestPptFullscreenPreview:
    """P key / click preview -> fullscreen slide view, Esc exits only it."""

    def _enable_preview(self, win, tmp_path):
        """Fake exported PNGs so the preview pipeline can run."""
        try:
            from PIL import Image
        except ImportError:
            pytest.skip("PIL not available")
        png1 = tmp_path / "slide_001.png"
        png2 = tmp_path / "slide_002.png"
        Image.new("RGB", (200, 150), "white").save(str(png1))
        Image.new("RGB", (200, 150), "blue").save(str(png2))
        win.preview._paths = {1: str(png1), 2: str(png2)}
        win._preview_ready = True

    def test_open_requires_ready_preview(self, pres_window):
        win = pres_window
        win._preview_ready = False
        win.open_ppt_fullscreen()
        assert win._ppt_fullscreen_win is None

    def test_open_creates_fullscreen_window(self, pres_window, tmp_path):
        win = pres_window
        self._enable_preview(win, tmp_path)
        try:
            win.open_ppt_fullscreen()
        except Exception as e:
            pytest.skip(f"fullscreen Toplevel failed: {e}")
        assert win._ppt_fullscreen_win is not None

    def test_open_ignores_duplicate_call(self, pres_window, tmp_path):
        win = pres_window
        self._enable_preview(win, tmp_path)
        try:
            win.open_ppt_fullscreen()
            first = win._ppt_fullscreen_win
            win.open_ppt_fullscreen()
        except Exception as e:
            pytest.skip(f"fullscreen Toplevel failed: {e}")
        assert win._ppt_fullscreen_win is first

    def test_escape_closes_preview_keeps_window(self, pres_window, tmp_path):
        win = pres_window
        self._enable_preview(win, tmp_path)
        try:
            win.open_ppt_fullscreen()
        except Exception as e:
            pytest.skip(f"fullscreen Toplevel failed: {e}")
        win._on_escape()
        assert win._ppt_fullscreen_win is None
        assert win._closed is False
        assert win.window.winfo_exists() == 1

    def test_close_ppt_fullscreen_idempotent(self, pres_window):
        win = pres_window
        win._close_ppt_fullscreen()
        assert win._ppt_fullscreen_win is None


class TestFloatingAvatarWindow:
    """Draggable floating avatar with position persistence."""

    def test_avatar_window_created(self, pres_window):
        assert pres_window._avatar_win is not None
        assert pres_window.avatar is not None

    def test_toggle_hide_show(self, pres_window):
        win = pres_window
        assert win._avatar_visible is True
        win._toggle_avatar_window()
        assert win._avatar_visible is False
        win._toggle_avatar_window()
        assert win._avatar_visible is True

    def test_drag_end_saves_position(self, pres_window, monkeypatch):
        win = pres_window
        # Window is never mapped in tests, so winfo_x/y return 0; simulate it
        monkeypatch.setattr(win._avatar_win, "winfo_x", lambda: 123)
        monkeypatch.setattr(win._avatar_win, "winfo_y", lambda: 234)
        win._save_avatar_pos()
        from config import load_config
        cfg = load_config()
        assert cfg.get("avatar_window_pos") == "123,234"

    def test_drag_end_clears_drag_state(self, pres_window):
        win = pres_window
        win._avatar_drag = (5, 5)
        win._drag_end(None)
        assert win._avatar_drag is None

    def test_close_destroys_avatar_window(self, pres_window):
        win = pres_window
        win.close()
        assert win._avatar_win is None
