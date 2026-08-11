"""
Tests for core/avatar.py — avatar color conversion, state logic,
and PNG base-image loading.

GUI rendering tests are skipped (require display). We test the
non-GUI logic: color conversion, state transitions, image loading,
and graceful degradation when the PNG asset is missing.
"""
import math
import os
import pytest

# Try importing — may fail without tkinter
try:
    from core.avatar import AvatarWidget
    HAS_TKINTER = True
except Exception:
    HAS_TKINTER = False

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")
AVATAR_PNG = os.path.join(ASSETS_DIR, "avatar_v2.png")
AVATAR_LEGACY_PNG = os.path.join(ASSETS_DIR, "avatar_q.png")


# ── Pure logic tests (no GUI needed) ──────────────────────────────

class TestHexWithAlpha:
    """The _hex_with_alpha method converts a hex color + alpha int
    into a blended RGB hex string."""

    def _make_avatar(self):
        """Create an AvatarWidget instance in headless mode."""
        if not HAS_TKINTER:
            pytest.skip("tkinter not available")
        import tkinter as tk
        try:
            root = tk.Tk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"Tk display not available: {e}")
        av = AvatarWidget(root, size=200, bg_color="#1a1a2e", accent="#4A90D9")
        return av, root

    def test_full_alpha_returns_accent(self):
        av, root = self._make_avatar()
        try:
            result = AvatarWidget._hex_with_alpha("#4A90D9", 255)
            # At full alpha (ratio=1.0), should be the accent color itself
            r = int("4A", 16)
            g = int("90", 16)
            b = int("D9", 16)
            expected = f"#{r:02x}{g:02x}{b:02x}".lower()
            assert result.lower() == expected.lower()
        finally:
            root.destroy()

    def test_zero_alpha_returns_bg_color(self):
        av, root = self._make_avatar()
        try:
            result = AvatarWidget._hex_with_alpha("#4A90D9", 0)
            # At zero alpha, should blend to the bg color #1a1a2e
            r = int("1a", 16)
            g = int("1a", 16)
            b = int("2e", 16)
            expected = f"#{r:02x}{g:02x}{b:02x}".lower()
            assert result.lower() == expected.lower()
        finally:
            root.destroy()

    def test_midpoint_alpha_is_between(self):
        av, root = self._make_avatar()
        try:
            result = AvatarWidget._hex_with_alpha("#ff0000", 128)
            # Should be between #1a1a2e and #ff0000
            r = int(result[1:3], 16)
            assert int("1a", 16) < r < int("ff", 16)
        finally:
            root.destroy()

    def test_strips_hash_prefix(self):
        av, root = self._make_avatar()
        try:
            with_hash = AvatarWidget._hex_with_alpha("#4A90D9", 128)
            without_hash = AvatarWidget._hex_with_alpha("4A90D9", 128)
            assert with_hash == without_hash
        finally:
            root.destroy()

    def test_returns_valid_hex_format(self):
        av, root = self._make_avatar()
        try:
            for alpha in [0, 64, 128, 200, 255]:
                result = AvatarWidget._hex_with_alpha("#4A90D9", alpha)
                assert result.startswith("#")
                assert len(result) == 7
                # Should be valid hex
                int(result[1:3], 16)
                int(result[3:5], 16)
                int(result[5:7], 16)
        finally:
            root.destroy()


class TestAvatarState:
    """Test that set_state transitions correctly."""

    def _make_avatar(self):
        if not HAS_TKINTER:
            pytest.skip("tkinter not available")
        import tkinter as tk
        try:
            root = tk.Tk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"Tk display not available: {e}")
        av = AvatarWidget(root, size=200, bg_color="#1a1a2e", accent="#4A90D9",
                          render_mode="photo")
        return av, root

    def test_initial_state_is_idle(self):
        av, root = self._make_avatar()
        try:
            assert av.state == "idle"
        finally:
            root.destroy()

    def test_set_state_speaking(self):
        av, root = self._make_avatar()
        try:
            av.set_state("speaking")
            assert av.state == "speaking"
        finally:
            root.destroy()

    def test_set_state_thinking(self):
        av, root = self._make_avatar()
        try:
            av.set_state("thinking")
            assert av.state == "thinking"
        finally:
            root.destroy()

    def test_set_state_back_to_idle(self):
        av, root = self._make_avatar()
        try:
            av.set_state("speaking")
            av.set_state("idle")
            assert av.state == "idle"
        finally:
            root.destroy()

    def test_idle_has_no_animation_loop(self):
        """Idle must be static (no after-loop) to avoid heartbeat jumps."""
        av, root = self._make_avatar()
        try:
            av.set_state("idle")
            # Idle draws once; no pending after() animation should be scheduled
            assert av._animation_id is None
        finally:
            root.destroy()

    def test_speaking_starts_animation_loop(self):
        """Speaking must schedule a frame loop for lip-sync."""
        av, root = self._make_avatar()
        try:
            av.set_state("speaking")
            assert av._animation_id is not None
        finally:
            root.destroy()

    def test_frame_resets_on_state_change(self):
        """After set_state, _frame should be reset (not still at the old value).
        The animation method immediately increments, so we check it's small."""
        av, root = self._make_avatar()
        try:
            av._frame = 999
            av.set_state("speaking")
            # set_state resets to 0, then _animate_speaking increments to 1
            assert av._frame < 999
        finally:
            root.destroy()


class TestAvatarGeometry:
    """Test avatar geometric properties."""

    def _make_avatar(self, size=200, accent="#4A90D9"):
        if not HAS_TKINTER:
            pytest.skip("tkinter not available")
        import tkinter as tk
        try:
            root = tk.Tk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"Tk display not available: {e}")
        av = AvatarWidget(root, size=size, bg_color="#1a1a2e", accent=accent)
        return av, root

    def test_center_is_half_size(self):
        av, root = self._make_avatar(size=300)
        try:
            assert av.center == 150
        finally:
            root.destroy()

    def test_accent_color_stored(self):
        av, root = self._make_avatar(accent="#FF0000")
        try:
            assert av.accent == "#FF0000"
        finally:
            root.destroy()

    def test_bg_color_stored(self):
        av, root = self._make_avatar()
        try:
            assert av.bg_color == "#1a1a2e"
        finally:
            root.destroy()


class TestAvatarImageLoading:
    """Test PNG base-image loading and graceful degradation."""

    def _make_avatar(self, image_path=None):
        if not HAS_TKINTER:
            pytest.skip("tkinter not available")
        import tkinter as tk
        try:
            root = tk.Tk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"Tk display not available: {e}")
        av = AvatarWidget(root, size=200, bg_color="#1a1a2e", accent="#4A90D9",
                          image_path=image_path, render_mode="photo")
        return av, root

    def test_loads_default_png_asset(self):
        """If assets/avatar_v2.png exists, the avatar should load it."""
        if not os.path.exists(AVATAR_PNG):
            pytest.skip("avatar_v2.png asset not present")
        av, root = self._make_avatar()
        try:
            assert av._image is not None
            assert len(av._breath_frames) > 0
            assert av._image_photo is not None
        finally:
            root.destroy()

    def test_falls_back_to_legacy_avatar(self, monkeypatch, tmp_path):
        """If avatar_v2 is missing but avatar_q exists, load the legacy one."""
        if not os.path.exists(AVATAR_LEGACY_PNG):
            pytest.skip("avatar_q.png asset not present")
        # Point DEFAULT_AVATAR_PATH at a non-existent v2 file so fallback triggers
        monkeypatch.setattr(
            "core.avatar.DEFAULT_AVATAR_PATH",
            str(tmp_path / "no_avatar_v2.png"))
        av, root = self._make_avatar(image_path=str(tmp_path / "no_avatar_v2.png"))
        try:
            # _load_base_image should fall back to legacy path
            assert av._image is not None
            assert os.path.basename(av._loaded_image_path) == "avatar_q.png"
        finally:
            root.destroy()

    def test_fit_image_preserves_aspect(self):
        from PIL import Image
        img = Image.new("RGB", (400, 200), "red")
        fitted = AvatarWidget._fit_image(img, 100, 100)
        assert fitted.width == 100
        assert fitted.height == 50  # aspect preserved

    def test_missing_image_falls_back_to_legacy(self, tmp_path):
        """A non-existent explicit image path falls back to the default asset."""
        missing = str(tmp_path / "nope.png")
        av, root = self._make_avatar(image_path=missing)
        try:
            # Falls back to the default avatar (v2 or legacy), never crashes
            assert av._image is not None
            assert len(av._breath_frames) > 0
            assert av.state == "idle"
        finally:
            root.destroy()

    def test_invalid_image_file_falls_back(self, tmp_path):
        """A corrupt image file should be caught and fall back."""
        bad_file = tmp_path / "bad.png"
        bad_file.write_bytes(b"this is not a png")
        av, root = self._make_avatar(image_path=str(bad_file))
        try:
            assert av._image is None
            assert av._breath_frames == []
        finally:
            root.destroy()

    def test_image_avatar_state_transitions(self):
        """With PNG loaded, all three states still animate without crash."""
        if not os.path.exists(AVATAR_PNG):
            pytest.skip("avatar_q.png asset not present")
        av, root = self._make_avatar()
        try:
            for state in ("speaking", "thinking", "idle"):
                av.set_state(state)
                assert av.state == state
        finally:
            root.destroy()

    def test_set_speaking_level_does_not_crash(self):
        av, root = self._make_avatar()
        try:
            av.set_speaking_level(0.5)
            assert True
        finally:
            root.destroy()

    def test_set_speaking_level_clamps(self):
        av, root = self._make_avatar()
        try:
            av.set_speaking_level(1.5)
            assert av._speaking_level == 1.0
            av.set_speaking_level(-1)
            assert av._speaking_level == 0.0
            av.set_speaking_level("bad")
            assert av._speaking_level == 0.5
        finally:
            root.destroy()

    def test_mouth_frame_index_mapping(self):
        """Level 0 -> closed frame, level 1 -> open frame."""
        av, root = self._make_avatar()
        try:
            # Simulate 4 mouth photos loaded
            av._mouth_photos = [object() for _ in range(4)]
            av.set_speaking_level(0.0)
            assert av._mouth_frame_index() == 0
            av.set_speaking_level(1.0)
            assert av._mouth_frame_index() == 3
            av.set_speaking_level(0.5)
            assert 1 <= av._mouth_frame_index() <= 2
        finally:
            root.destroy()

    def test_mouth_frames_loaded_from_assets(self):
        """When mouth PNGs exist (v2 or legacy), avatar should load them."""
        mouth_v2 = os.path.join(ASSETS_DIR, "avatar_v2_mouth_0_closed.png")
        mouth_legacy = os.path.join(ASSETS_DIR, "avatar_mouth_0_closed.png")
        if not (os.path.exists(mouth_v2) or os.path.exists(mouth_legacy)):
            pytest.skip("mouth frames not present")
        av, root = self._make_avatar()
        try:
            assert len(av._mouth_photos) >= 2
        finally:
            root.destroy()

    def test_v2_avatar_prefers_v2_mouth_frames(self):
        """When avatar_v2 is loaded and v2 mouth frames exist, use them."""
        mouth_v2 = os.path.join(ASSETS_DIR, "avatar_v2_mouth_0_closed.png")
        if not os.path.exists(mouth_v2):
            pytest.skip("v2 mouth frames not present")
        av, root = self._make_avatar()
        try:
            assert av._image_path_uses_v2() is True
            # Should have loaded the v2 pattern frames
            assert len(av._mouth_photos) >= 4
        finally:
            root.destroy()

    def test_gesture_wave_loaded_from_assets(self):
        """When wave PNG exists, avatar should load it."""
        if not os.path.exists(os.path.join(ASSETS_DIR, "avatar_wave.png")):
            pytest.skip("wave frame not present")
        av, root = self._make_avatar()
        try:
            assert "wave" in av._gesture_photos
        finally:
            root.destroy()

    def test_play_gesture_transitions_state(self):
        """play_gesture should set state to 'gesture' and return True."""
        if not os.path.exists(os.path.join(ASSETS_DIR, "avatar_wave.png")):
            pytest.skip("wave frame not present")
        av, root = self._make_avatar()
        try:
            result = av.play_gesture("wave")
            assert result is True
            assert av.state == "gesture"
        finally:
            root.destroy()

    def test_play_unknown_gesture_returns_false(self):
        av, root = self._make_avatar()
        try:
            assert av.play_gesture("moonwalk") is False
        finally:
            root.destroy()

    def test_missing_mouth_frames_fall_back_to_base(self):
        """Without mouth PNGs, mouth_photos should fall back to base image."""
        av, root = self._make_avatar()
        try:
            # If no mouth assets, fallback list should be non-empty
            assert len(av._mouth_photos) > 0
        finally:
            root.destroy()


class TestDynamicSpeech:
    """Dynamic narration: pseudo-speech envelope, nod gesture, blink."""

    def _make_avatar(self):
        if not HAS_TKINTER:
            pytest.skip("tkinter not available")
        import tkinter as tk
        try:
            root = tk.Tk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"Tk display not available: {e}")
        av = AvatarWidget(root, size=200, bg_color="#1a1a2e", accent="#4A90D9",
                          render_mode="photo")
        return av, root

    def test_speech_envelope_within_range(self):
        """Envelope must stay in [0, 1] across many frames."""
        av, root = self._make_avatar()
        try:
            for f in range(600):
                av._frame = f
                level = av._speech_envelope()
                assert 0.0 <= level <= 1.0
        finally:
            root.destroy()

    def test_speech_envelope_has_phrase_pauses(self):
        """Envelope returns 0 during phrase pauses (frame % 140 < 14)."""
        av, root = self._make_avatar()
        try:
            av._frame = 0
            assert av._speech_envelope() == 0.0
            av._frame = 140
            assert av._speech_envelope() == 0.0
        finally:
            root.destroy()

    def test_speech_envelope_varies_over_time(self):
        """Envelope must not be a constant (natural mouth motion)."""
        av, root = self._make_avatar()
        try:
            values = set()
            for f in range(20, 140):
                av._frame = f
                values.add(round(av._speech_envelope(), 3))
            assert len(values) > 10
        finally:
            root.destroy()

    def test_nod_gesture_registered(self):
        """'nod' is a valid gesture name (virtual, no dedicated asset)."""
        av, root = self._make_avatar()
        try:
            if av._image is None:
                pytest.skip("no avatar PNG loaded")
            assert av.play_gesture("nod") is True
            assert av.state == "gesture"
        finally:
            root.destroy()

    def test_play_gesture_return_state_speaking(self):
        """play_gesture(return_state='speaking') remembers the return state."""
        av, root = self._make_avatar()
        try:
            if av._image is None:
                pytest.skip("no avatar PNG loaded")
            av.set_state("speaking")
            av.play_gesture("nod", return_state="speaking")
            assert av._gesture_return_state == "speaking"
        finally:
            root.destroy()

    def test_play_gesture_invalid_return_state_falls_back_idle(self):
        av, root = self._make_avatar()
        try:
            if av._image is None:
                pytest.skip("no avatar PNG loaded")
            av.play_gesture("nod", return_state="moonwalk")
            assert av._gesture_return_state == "idle"
        finally:
            root.destroy()

    def test_blink_photo_built_when_image_loaded(self):
        """Blink photo (squashed base) exists when the PNG is loaded."""
        av, root = self._make_avatar()
        try:
            if av._image is not None:
                assert av._blink_photo is not None
        finally:
            root.destroy()

    def test_blink_scheduler_scheduled_for_image_avatar(self):
        """Image-based avatars run the lightweight blink loop."""
        av, root = self._make_avatar()
        try:
            if av._image is not None:
                assert av._blink_job is not None
        finally:
            root.destroy()


# ── Vector (layered rig) rendering mode ────────────────────────

class TestVectorRenderer:
    """Pure-logic tests for the layered procedural renderer (no GUI)."""

    BASE_PARAMS = {
        "tilt": 0.0, "bob": 0.0, "sway": 0.0, "blink": 0.0,
        "gaze_x": 0.0, "gaze_y": 0.0, "brow": 0.0, "mouth": 0.0,
        "wave": None, "swing": 0.0,
    }

    def _renderer(self):
        from core.avatar import VectorAvatarRenderer
        return VectorAvatarRenderer()

    def test_draw_returns_rgba_image_of_size(self):
        r = self._renderer()
        img = r.draw(200, dict(self.BASE_PARAMS))
        assert img.size == (200, 200)
        assert img.mode == "RGBA"

    def test_draw_has_visible_pixels(self):
        r = self._renderer()
        img = r.draw(200, dict(self.BASE_PARAMS))
        # Some pixels must be opaque (the character is drawn)
        alphas = img.getchannel("A").tobytes()
        assert max(alphas) > 200
        assert sum(1 for a in alphas if a > 0) > 500

    def test_draw_with_all_states(self):
        """Renderer must not crash for any parameter combination."""
        r = self._renderer()
        variants = [
            {"mouth": 1.0, "brow": 1.0},
            {"blink": 1.0},
            {"wave": -140.0, "tilt": 5.0},
            {"gaze_x": 4.0, "gaze_y": -2.5, "mouth": 0.5},
            {"bob": 7.0, "sway": 2.0, "swing": 300.0},
        ]
        for v in variants:
            p = dict(self.BASE_PARAMS)
            p.update(v)
            img = r.draw(160, p)
            assert img.size == (160, 160)

    def test_open_mouth_differs_from_closed(self):
        r = self._renderer()
        closed = r.draw(120, dict(self.BASE_PARAMS, mouth=0.0))
        opened = r.draw(120, dict(self.BASE_PARAMS, mouth=1.0))
        assert closed.tobytes() != opened.tobytes()


class TestVectorWidget:
    """AvatarWidget in vector mode: gestures, blink, params."""

    def _make_avatar(self):
        if not HAS_TKINTER:
            pytest.skip("tkinter not available")
        import tkinter as tk
        try:
            root = tk.Tk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"Tk display not available: {e}")
        av = AvatarWidget(root, size=160, bg_color="#1a1a2e", accent="#4A90D9",
                          render_mode="vector")
        return av, root

    def test_vector_mode_flag(self):
        av, root = self._make_avatar()
        try:
            assert av.render_mode == "vector"
            assert av._image is None  # no PNG assets used
            assert av._vector_renderer is not None
        finally:
            root.destroy()

    def test_vec_params_states_in_range(self):
        av, root = self._make_avatar()
        try:
            for state in ("idle", "speaking", "thinking"):
                av.state = state
                for f in range(0, 300, 17):
                    av._frame = f
                    p = av._vec_params()
                    assert 0.0 <= p["mouth"] <= 1.0
                    assert 0.0 <= p["blink"] <= 1.0
                    assert 0.0 <= p["brow"] <= 1.0
        finally:
            root.destroy()

    def test_blink_level_sequence(self):
        av, root = self._make_avatar()
        try:
            av._vec_blink_t = -1
            assert av._vec_blink_level() == 0.0
            av._vec_blink_t = 4   # fully closed hold
            assert av._vec_blink_level() == 1.0
            av._vec_blink_t = 6   # reopening halfway
            assert 0.0 < av._vec_blink_level() < 1.0
        finally:
            root.destroy()

    def test_gestures_work_without_assets(self):
        """Vector gestures are procedural — no PNG required."""
        av, root = self._make_avatar()
        try:
            assert av.play_gesture("wave") is True
            assert av.state == "gesture"
            assert av.play_gesture("nod", return_state="speaking") is True
            assert av._gesture_return_state == "speaking"
            assert av.play_gesture("moonwalk") is False
        finally:
            root.destroy()

    def test_set_state_keeps_loop_alive(self):
        av, root = self._make_avatar()
        try:
            for state in ("speaking", "idle", "thinking"):
                av.set_state(state)
                assert av.state == state
                assert av._animation_id is not None
        finally:
            root.destroy()
