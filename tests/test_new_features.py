"""
Tests for the feature enhancements:
- TTSEngine synthesis cache / prefetch / stop-token invalidation
- SettingsDialog percent parsing helper
- New config keys (external_ppt_play) and voice list integrity
"""
import os
import threading
import time
from unittest.mock import patch, MagicMock

import pytest


# ── Fake edge-tts with call counting ─────────────────────────────────


class _CountingCommunicate:
    """Fake edge_tts.Communicate that counts instantiations."""
    calls = 0

    def __init__(self, text, voice, rate, volume):
        _CountingCommunicate.calls += 1
        self.text = text

    async def save(self, path):
        with open(path, "wb") as f:
            f.write(b"FAKE_MP3" * 10)

    async def stream(self):
        """Yield fake audio + two word boundaries (100ns tick units)."""
        yield {"type": "audio", "data": b"FAKE_MP3" * 10}
        yield {"type": "WordBoundary", "offset": 0, "duration": 4000000,
               "text": "你好"}
        yield {"type": "WordBoundary", "offset": 5000000, "duration": 4000000,
               "text": "世界"}


@pytest.fixture
def fake_edge_tts():
    _CountingCommunicate.calls = 0
    mod = MagicMock()
    mod.Communicate = _CountingCommunicate
    with patch.dict("sys.modules", {"edge_tts": mod}):
        yield mod


# ── Synthesis cache ──────────────────────────────────────────────────


class TestSynthesisCache:

    def test_same_text_synthesized_once(self, clean_config, fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        p1 = engine.synthesize("缓存测试文本")
        p2 = engine.synthesize("缓存测试文本")
        assert p1 is not None and p1 == p2
        assert _CountingCommunicate.calls == 1
        engine.cleanup()

    def test_different_text_synthesized_separately(self, clean_config, fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        p1 = engine.synthesize("文本一")
        p2 = engine.synthesize("文本二")
        assert p1 != p2
        assert _CountingCommunicate.calls == 2
        engine.cleanup()

    def test_has_cache_reflects_state(self, clean_config, fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        assert engine.has_cache("待缓存文本") is False
        engine.synthesize("待缓存文本")
        assert engine.has_cache("待缓存文本") is True
        assert engine.has_cache("其他文本") is False
        engine.cleanup()

    def test_cache_cleared_on_cleanup(self, clean_config, fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        engine.synthesize("清理测试")
        assert engine.has_cache("清理测试") is True
        engine.cleanup()
        assert engine.has_cache("清理测试") is False


# ── Prefetch ─────────────────────────────────────────────────────────


class TestPrefetch:

    def test_prefetch_empty_text_noop(self, clean_config, fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        engine.prefetch("")
        engine.prefetch("   ")
        engine.prefetch(None)
        time.sleep(0.2)
        assert _CountingCommunicate.calls == 0
        engine.cleanup()

    def test_prefetch_fills_cache(self, clean_config, fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        done = threading.Event()
        orig = engine.synthesize_async

        def wrapped(text, cb, *a, **k):
            def _cb(path):
                if cb:
                    cb(path)
                done.set()
            orig(text, _cb, *a, **k)

        engine.synthesize_async = wrapped
        engine.prefetch("预取文本")
        assert done.wait(timeout=5)
        assert engine.has_cache("预取文本") is True
        engine.cleanup()

    def test_prefetch_skips_cached(self, clean_config, fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        engine.synthesize("已缓存")
        assert _CountingCommunicate.calls == 1
        engine.prefetch("已缓存")
        time.sleep(0.2)
        # No extra synthesis for already-cached text
        assert _CountingCommunicate.calls == 1
        engine.cleanup()


# ── Playback stop-token ──────────────────────────────────────────────


class TestStopToken:

    def test_stop_bumps_play_token(self, clean_config):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        before = engine._play_token
        engine.stop()
        assert engine._play_token == before + 1
        engine.cleanup()

    def test_play_audio_bumps_play_token(self, clean_config):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        before = engine._play_token
        engine.play_audio("nonexistent.mp3")
        assert engine._play_token == before + 1
        engine.cleanup()


# ── Settings helper & config keys ────────────────────────────────────


class TestSettingsHelpers:

    def test_parse_percent_plus(self):
        from main import SettingsDialog
        assert SettingsDialog._parse_percent("+25%") == 25

    def test_parse_percent_minus(self):
        from main import SettingsDialog
        assert SettingsDialog._parse_percent("-10%") == -10

    def test_parse_percent_plain(self):
        from main import SettingsDialog
        assert SettingsDialog._parse_percent("0%") == 0

    def test_parse_percent_invalid(self):
        from main import SettingsDialog
        assert SettingsDialog._parse_percent("abc") == 0
        assert SettingsDialog._parse_percent(None) == 0


class TestConfigEnhancements:

    def test_external_ppt_play_default_false(self, clean_config):
        cfg = clean_config.load_config()
        assert cfg["external_ppt_play"] is False

    def test_external_ppt_play_roundtrip(self, clean_config):
        clean_config.set_config_value("external_ppt_play", True)
        assert clean_config.load_config()["external_ppt_play"] is True

    def test_tts_voices_unique(self):
        from config import TTS_VOICES
        values = list(TTS_VOICES.values())
        assert len(values) == len(set(values)), "语音列表存在重复角色"
        assert all(v.startswith("zh-CN-") for v in values)


# ── Word-boundary streaming (video-stream lip-sync) ──────────────────


class TestWordBoundaries:

    def test_synthesize_with_boundaries_returns_timings(self, clean_config,
                                                        fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        result = engine.synthesize_with_boundaries("你好世界")
        assert result is not None
        path, boundaries = result
        assert os.path.exists(path)
        assert len(boundaries) == 2
        # 100ns ticks -> ms conversion
        assert boundaries[0]["start_ms"] == 0.0
        assert boundaries[0]["duration_ms"] == 400.0
        assert boundaries[1]["start_ms"] == 500.0
        assert boundaries[0]["text"] == "你好"
        engine.cleanup()

    def test_boundaries_cached_second_call_no_resynthesis(self, clean_config,
                                                          fake_edge_tts):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        r1 = engine.synthesize_with_boundaries("重复合成测试")
        calls1 = _CountingCommunicate.calls
        r2 = engine.synthesize_with_boundaries("重复合成测试")
        assert r1[0] == r2[0]
        assert r1[1] == r2[1]
        assert _CountingCommunicate.calls == calls1  # cache hit
        engine.cleanup()

    def test_synthesize_with_boundaries_empty_text(self, clean_config):
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        assert engine.synthesize_with_boundaries("") is None
        assert engine.synthesize_with_boundaries(None) is None
        engine.cleanup()


class TestLevelAt:
    """Mouth level from word boundaries at a playback position."""

    BOUNDS = [
        {"start_ms": 0.0, "duration_ms": 400.0, "text": "你好"},
        {"start_ms": 500.0, "duration_ms": 400.0, "text": "世界"},
    ]
    STARTS = [b["start_ms"] for b in BOUNDS]

    def test_level_inside_word_is_high(self):
        from core.tts_engine import TTSEngine
        level = TTSEngine._level_at(self.BOUNDS, self.STARTS, 200.0)
        assert 0.45 <= level <= 1.0

    def test_level_in_long_gap_is_low(self):
        from core.tts_engine import TTSEngine
        bounds = [
            {"start_ms": 0.0, "duration_ms": 100.0, "text": "a"},
            {"start_ms": 2000.0, "duration_ms": 100.0, "text": "b"},
        ]
        level = TTSEngine._level_at(bounds, [0.0, 2000.0], 1000.0)
        assert level <= 0.1

    def test_level_empty_boundaries(self):
        from core.tts_engine import TTSEngine
        assert TTSEngine._level_at([], [], 100.0) == 0.05

    def test_level_always_in_range(self):
        from core.tts_engine import TTSEngine
        for pos in range(0, 1000, 25):
            level = TTSEngine._level_at(self.BOUNDS, self.STARTS, float(pos))
            assert 0.0 <= level <= 1.0


class TestAvatarAudioSync:
    """Real-audio lip-sync API on the avatar widget."""

    def _make_avatar(self):
        try:
            import tkinter as tk
        except ImportError:
            pytest.skip("tkinter not available")
        try:
            root = tk.Tk()
            root.withdraw()
        except Exception as e:
            pytest.skip(f"Tk display not available: {e}")
        from core.avatar import AvatarWidget
        av = AvatarWidget(root, size=120, bg_color="#1a1a2e", accent="#4A90D9")
        return av, root

    def test_audio_sync_toggle(self):
        av, root = self._make_avatar()
        try:
            assert av._audio_sync is False
            av.start_audio_sync()
            assert av._audio_sync is True
            av.stop_audio_sync()
            assert av._audio_sync is False
        finally:
            root.destroy()

    def test_set_audio_level_clamped(self):
        av, root = self._make_avatar()
        try:
            av.set_audio_level(1.5)
            assert av._sync_level == 1.0
            av.set_audio_level(-3)
            assert av._sync_level == 0.0
            av.set_audio_level("bad")
            av.set_audio_level(0.42)
            assert abs(av._sync_level - 0.42) < 1e-9
        finally:
            root.destroy()

    def test_sync_freshness(self):
        av, root = self._make_avatar()
        try:
            av.set_audio_level(0.5)
            assert av._sync_is_fresh() is True
            av._sync_last_update -= 1.0  # simulate stale data
            assert av._sync_is_fresh() is False
        finally:
            root.destroy()


# ── edge-tts 7.x compatibility (WordBoundary opt-in) ──────────────────


class TestEdgeTtsCompat:

    def test_requests_word_boundary_on_7x(self, clean_config):
        """edge-tts >= 7.x defaults to SentenceBoundary; we must opt in."""
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        captured = {}

        class Fake7x:
            def __init__(self, text, voice, rate, volume, boundary=None):
                captured["boundary"] = boundary

        mod = MagicMock()
        mod.Communicate = Fake7x
        with patch.dict("sys.modules", {"edge_tts": mod}):
            engine._make_communicate("hi", "v", "+0%", "+0%")
        assert captured["boundary"] == "WordBoundary"

    def test_legacy_signature_without_boundary_param(self, clean_config):
        """edge-tts 6.x has no boundary param — must not break."""
        from core.tts_engine import TTSEngine
        engine = TTSEngine()
        captured = {}

        class Fake6x:
            def __init__(self, text, voice, rate, volume):
                captured["text"] = text

        mod = MagicMock()
        mod.Communicate = Fake6x
        with patch.dict("sys.modules", {"edge_tts": mod}):
            engine._make_communicate("hi", "v", "+0%", "+0%")
        assert captured["text"] == "hi"


# ── Content-driven gestures (nod at sentence pauses) ─────────────────


class TestGapDrivenGestures:

    def test_compute_gap_points_detects_sentence_pauses(self):
        from presentation_window import PresentationWindow
        bounds = [
            {"start_ms": 0.0, "duration_ms": 400.0, "text": "词1"},
            {"start_ms": 900.0, "duration_ms": 400.0, "text": "词2"},
            {"start_ms": 1400.0, "duration_ms": 300.0, "text": "词3"},
        ]
        # gap1 = 500ms (>= 380) -> point; gap2 = 100ms -> none
        pts = PresentationWindow._compute_gap_points(bounds)
        assert len(pts) == 1
        assert 400.0 < pts[0] < 900.0

    def test_compute_gap_points_empty_boundaries(self):
        from presentation_window import PresentationWindow
        assert PresentationWindow._compute_gap_points([]) == []
        assert PresentationWindow._compute_gap_points(
            [{"start_ms": 0.0, "duration_ms": 100.0, "text": "a"}]) == []
