"""
Tests for core/tts_engine.py — TTS synthesis & audio playback logic.
"""
import os
import threading
import time
from unittest.mock import patch, MagicMock

import pytest

from core.tts_engine import TTSEngine


class TestTTSEngineInit:

    def test_init_creates_temp_dir(self):
        engine = TTSEngine()
        assert os.path.isdir(engine._temp_dir)
        engine.cleanup()

    def test_counter_starts_at_zero(self):
        engine = TTSEngine()
        assert engine._counter == 0
        engine.cleanup()

    def test_is_playing_false_initially(self):
        engine = TTSEngine()
        assert engine.is_playing is False
        engine.cleanup()


class TestGetTempPath:

    def test_increments_counter(self):
        engine = TTSEngine()
        p1 = engine._get_temp_path()
        p2 = engine._get_temp_path()
        assert engine._counter == 2
        assert p1 != p2
        engine.cleanup()

    def test_path_in_temp_dir(self):
        engine = TTSEngine()
        path = engine._get_temp_path()
        assert os.path.dirname(path) == engine._temp_dir
        assert path.endswith(".mp3")
        engine.cleanup()


class TestSynthesize:

    def test_empty_text_returns_none(self, clean_config):
        engine = TTSEngine()
        assert engine.synthesize("") is None
        engine.cleanup()

    def test_whitespace_only_returns_none(self, clean_config):
        engine = TTSEngine()
        assert engine.synthesize("   ") is None
        engine.cleanup()

    def test_none_text_returns_none(self, clean_config):
        engine = TTSEngine()
        assert engine.synthesize(None) is None
        engine.cleanup()

    def test_synthesize_success(self, clean_config):
        """Mock edge_tts to simulate a successful synthesis."""
        engine = TTSEngine()

        # Create a fake communicate object
        class FakeCommunicate:
            def __init__(self, text, voice, rate, volume):
                self.text = text
                self.voice = voice
                self.rate = rate
                self.volume = volume

            async def save(self, path):
                # Write a dummy MP3 file
                with open(path, "wb") as f:
                    f.write(b"FAKE_MP3_DATA" * 100)

        # Mock the edge_tts module
        fake_edge_tts = MagicMock()
        fake_edge_tts.Communicate = FakeCommunicate

        with patch.dict("sys.modules", {"edge_tts": fake_edge_tts}):
            result = engine.synthesize("测试文本", voice="zh-CN-XiaoxiaoNeural")

        assert result is not None
        assert os.path.exists(result)
        assert os.path.getsize(result) > 0
        engine.cleanup()

    def test_synthesize_uses_config_voice(self, clean_config):
        """If voice not passed, should use config default."""
        clean_config.set_config_value("tts_voice", "zh-CN-YunxiNeural")
        engine = TTSEngine()

        captured_voice = {}

        class FakeCommunicate:
            def __init__(self, text, voice, rate, volume):
                captured_voice["voice"] = voice

            async def save(self, path):
                with open(path, "wb") as f:
                    f.write(b"DATA")

        fake_edge_tts = MagicMock()
        fake_edge_tts.Communicate = FakeCommunicate

        with patch.dict("sys.modules", {"edge_tts": fake_edge_tts}):
            engine.synthesize("测试")

        assert captured_voice["voice"] == "zh-CN-YunxiNeural"
        engine.cleanup()

    def test_synthesize_handles_exception(self, clean_config):
        """If edge_tts fails, should return None."""
        engine = TTSEngine()

        class FakeCommunicate:
            def __init__(self, *args, **kwargs):
                pass

            async def save(self, path):
                raise Exception("TTS error")

        fake_edge_tts = MagicMock()
        fake_edge_tts.Communicate = FakeCommunicate

        with patch.dict("sys.modules", {"edge_tts": fake_edge_tts}):
            result = engine.synthesize("测试")

        assert result is None
        engine.cleanup()


class TestStop:

    def test_stop_sets_playing_false(self, clean_config):
        engine = TTSEngine()
        engine._playing = True
        engine.stop()
        assert engine.is_playing is False
        engine.cleanup()

    def test_stop_sets_stop_flag(self, clean_config):
        engine = TTSEngine()
        engine._stop_flag = False
        engine.stop()
        assert engine._stop_flag is True
        engine.cleanup()


class TestCleanup:

    def test_cleanup_removes_temp_dir(self):
        engine = TTSEngine()
        temp_dir = engine._temp_dir
        assert os.path.isdir(temp_dir)
        engine.cleanup()
        assert not os.path.isdir(temp_dir)

    def test_cleanup_idempotent(self):
        engine = TTSEngine()
        engine.cleanup()
        # Second call should not raise
        engine.cleanup()


class TestPlayAudio:

    def test_play_nonexistent_file_calls_on_complete(self, clean_config):
        """If file doesn't exist, should still call on_complete."""
        engine = TTSEngine()
        callback_called = threading.Event()
        engine.play_audio("nonexistent.mp3", on_complete=callback_called.set)
        assert callback_called.wait(timeout=2)
        engine.cleanup()

    def test_play_none_path_calls_on_complete(self, clean_config):
        engine = TTSEngine()
        callback_called = threading.Event()
        engine.play_audio(None, on_complete=callback_called.set)
        assert callback_called.wait(timeout=2)
        engine.cleanup()
