"""
TTS Engine - Text-to-Speech using edge-tts (Microsoft Edge TTS).
Free, high quality, supports Chinese voices.

Features:
- Synthesis cache: identical (voice, rate, volume, text) only synthesized once
- Prefetch: pre-synthesize upcoming scripts in the background
- Token-guarded playback: stop()/new play invalidates stale completions
- Word-boundary streaming: collects per-word timestamps so playback can
  drive real-time lip-sync and subtitles (video-stream style)

Security: Temp file cleanup via atexit, text length limit, error sanitization.
"""
import asyncio
import bisect
import hashlib
import math
import os
import sys
import tempfile
import threading
import time
import atexit

# Add parent dir to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import load_config, MAX_TTS_INPUT_CHARS
from core.utils import _sanitize_error


class TTSEngine:
    """TTS engine wrapper using edge-tts."""

    def __init__(self):
        self._temp_dir = tempfile.mkdtemp(prefix="tts_")
        self._counter = 0
        self._playing = False
        self._stop_flag = False

        # Synthesis cache: {cache_key: {"path": str, "boundaries": list|None}}
        self._cache = {}
        self._cache_lock = threading.Lock()
        # In-flight synthesis locks to avoid duplicate work for the same key
        self._pending = {}

        # Playback token: each play_audio bumps it; stale completions are dropped
        self._play_token = 0
        self._token_lock = threading.Lock()

        # Register cleanup on exit/crash
        atexit.register(self._cleanup_on_exit)

    def _cleanup_on_exit(self):
        """Clean up temp files on application exit."""
        try:
            import shutil
            shutil.rmtree(self._temp_dir, ignore_errors=True)
        except Exception:
            pass

    def _get_temp_path(self):
        """Get a unique temp file path for audio output."""
        self._counter += 1
        return os.path.join(self._temp_dir, f"tts_{self._counter}.mp3")

    @staticmethod
    def _cache_key(text, voice, rate, volume):
        """Cache key for a synthesis request."""
        digest = hashlib.md5(text.encode("utf-8")).hexdigest()
        return f"{voice}|{rate}|{volume}|{digest}"

    def synthesize(self, text, voice=None, rate=None, volume=None):
        """
        Synthesize text to an MP3 audio file.

        Args:
            text: Text to synthesize
            voice: Voice name (optional, uses config default)
            rate: Speech rate like "+0%" or "-10%" (optional)
            volume: Volume like "+0%" or "-20%" (optional)

        Returns:
            str: Path to the generated MP3 file, or None on failure
        """
        if not text or not text.strip():
            return None

        # Input size limit (DoS protection)
        if len(text) > MAX_TTS_INPUT_CHARS:
            text = text[:MAX_TTS_INPUT_CHARS]
            print(f"[TTS] 文本过长，已截断至 {MAX_TTS_INPUT_CHARS} 字符")

        config = load_config()
        voice = voice or config.get("tts_voice", "zh-CN-XiaoxiaoNeural")
        rate = rate or config.get("tts_rate", "+0%")
        volume = volume or config.get("tts_volume", "+0%")

        # Cache hit: same voice/rate/volume/text synthesized only once
        key = self._cache_key(text, voice, rate, volume)
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached and os.path.exists(cached["path"]):
                return cached["path"]
            pending_lock = self._pending.get(key)
            if pending_lock is None:
                pending_lock = threading.Lock()
                self._pending[key] = pending_lock

        # Serialize concurrent synthesis for the same key
        with pending_lock:
            with self._cache_lock:
                cached = self._cache.get(key)
                if cached and os.path.exists(cached["path"]):
                    return cached["path"]

            output_path = self._do_synthesize(text, voice, rate, volume)
            if output_path:
                with self._cache_lock:
                    self._cache[key] = {"path": output_path, "boundaries": None}
            return output_path

    def synthesize_with_boundaries(self, text, voice=None, rate=None, volume=None):
        """
        Synthesize text and collect per-word timestamps (WordBoundary).

        Returns:
            (audio_path, boundaries) on success, None on failure.
            boundaries: [{"start_ms", "duration_ms", "text"}, ...]
        """
        if not text or not text.strip():
            return None

        if len(text) > MAX_TTS_INPUT_CHARS:
            text = text[:MAX_TTS_INPUT_CHARS]

        config = load_config()
        voice = voice or config.get("tts_voice", "zh-CN-XiaoxiaoNeural")
        rate = rate or config.get("tts_rate", "+0%")
        volume = volume or config.get("tts_volume", "+0%")

        key = self._cache_key(text, voice, rate, volume)
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached and cached.get("boundaries") \
                    and os.path.exists(cached["path"]):
                return cached["path"], cached["boundaries"]
            pending_lock = self._pending.get(key)
            if pending_lock is None:
                pending_lock = threading.Lock()
                self._pending[key] = pending_lock

        with pending_lock:
            with self._cache_lock:
                cached = self._cache.get(key)
                if cached and cached.get("boundaries") \
                        and os.path.exists(cached["path"]):
                    return cached["path"], cached["boundaries"]

            output_path, boundaries = self._do_synthesize_stream(
                text, voice, rate, volume)
            if output_path:
                with self._cache_lock:
                    self._cache[key] = {"path": output_path,
                                        "boundaries": boundaries or []}
                return output_path, boundaries or []
            return None

    def synthesize_with_boundaries_async(self, text, callback,
                                         voice=None, rate=None, volume=None):
        """Background version of synthesize_with_boundaries.
        callback receives (audio_path, boundaries) or None."""
        def worker():
            result = self.synthesize_with_boundaries(text, voice, rate, volume)
            if callback:
                callback(result)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

    def _make_communicate(self, text, voice, rate, volume):
        """Create an edge-tts Communicate.

        edge-tts >= 7.x defaults to SentenceBoundary events, which breaks
        lip-sync; request WordBoundary explicitly when supported.
        """
        import inspect

        import edge_tts
        kwargs = {"text": text, "voice": voice, "rate": rate,
                  "volume": volume}
        try:
            if "boundary" in inspect.signature(
                    edge_tts.Communicate.__init__).parameters:
                kwargs["boundary"] = "WordBoundary"
        except (TypeError, ValueError):
            pass
        return edge_tts.Communicate(**kwargs)

    def _do_synthesize(self, text, voice, rate, volume):
        """Actually call edge-tts and produce an MP3 file."""
        output_path = self._get_temp_path()

        try:
            # Run edge-tts in async loop
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                communicate = self._make_communicate(text, voice, rate, volume)
                loop.run_until_complete(communicate.save(output_path))
            finally:
                loop.close()

            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                return output_path

            # Clean up empty file
            if os.path.exists(output_path):
                os.remove(output_path)
            return None

        except Exception as e:
            print(f"[TTS Error] {_sanitize_error(e)}")
            # Clean up failed file
            if os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except Exception:
                    pass
            return None

    def _do_synthesize_stream(self, text, voice, rate, volume):
        """Stream-synthesize via edge-tts, collecting audio + word boundaries."""
        output_path = self._get_temp_path()

        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                communicate = self._make_communicate(text, voice, rate, volume)
                boundaries = loop.run_until_complete(
                    self._collect_stream(communicate, output_path))
            finally:
                loop.close()

            if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                return output_path, boundaries

            if os.path.exists(output_path):
                os.remove(output_path)
            return None, []

        except Exception as e:
            print(f"[TTS Stream Error] {_sanitize_error(e)}")
            if os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except Exception:
                    pass
            return None, []

    @staticmethod
    async def _collect_stream(communicate, out_path):
        """Consume the edge-tts stream: write audio, record word timings."""
        boundaries = []
        with open(out_path, "wb") as f:
            async for chunk in communicate.stream():
                ctype = chunk.get("type")
                if ctype == "audio":
                    f.write(chunk.get("data", b""))
                elif ctype == "WordBoundary":
                    # edge-tts offsets/durations are 100ns ticks -> ms
                    boundaries.append({
                        "start_ms": float(chunk.get("offset", 0)) / 10000.0,
                        "duration_ms": float(chunk.get("duration", 0)) / 10000.0,
                        "text": chunk.get("text", ""),
                    })
        return boundaries

    @staticmethod
    def _level_at(boundaries, starts, pos_ms):
        """Mouth opening level (0..1) at a playback position.

        Inside a word: oscillate open/close to mimic syllables.
        Between words: mostly closed (small level when the gap is tiny).
        """
        i = bisect.bisect_right(starts, pos_ms) - 1
        if i >= 0:
            b = boundaries[i]
            end = b["start_ms"] + b["duration_ms"]
            if pos_ms <= end:
                local = pos_ms - b["start_ms"]
                syl = (math.sin(local * 0.045) + 1) / 2.0
                return 0.45 + 0.55 * syl
            if i + 1 < len(boundaries):
                gap = boundaries[i + 1]["start_ms"] - pos_ms
                if gap < 120:
                    return 0.25
        return 0.05

    def synthesize_async(self, text, callback, voice=None, rate=None, volume=None):
        """
        Synthesize text in a background thread.

        Args:
            text: Text to synthesize
            callback: Function(audio_path) called when done
            voice, rate, volume: Optional overrides
        """
        def worker():
            path = self.synthesize(text, voice, rate, volume)
            if callback:
                callback(path)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

    def prefetch(self, text, voice=None, rate=None, volume=None):
        """
        Pre-synthesize text in the background (result lands in the cache).
        No-op for empty text. Safe to call repeatedly.
        """
        if not text or not text.strip():
            return
        config = load_config()
        voice = voice or config.get("tts_voice", "zh-CN-XiaoxiaoNeural")
        rate = rate or config.get("tts_rate", "+0%")
        volume = volume or config.get("tts_volume", "+0%")

        key = self._cache_key(text, voice, rate, volume)
        with self._cache_lock:
            cached = self._cache.get(key)
        if cached and os.path.exists(cached["path"]):
            return
        self.synthesize_async(text, None, voice, rate, volume)

    def has_cache(self, text, voice=None, rate=None, volume=None):
        """Whether an audio file for this text is already cached."""
        if not text or not text.strip():
            return False
        config = load_config()
        voice = voice or config.get("tts_voice", "zh-CN-XiaoxiaoNeural")
        rate = rate or config.get("tts_rate", "+0%")
        volume = volume or config.get("tts_volume", "+0%")
        key = self._cache_key(text, voice, rate, volume)
        with self._cache_lock:
            cached = self._cache.get(key)
        return bool(cached and os.path.exists(cached["path"]))

    def play_audio(self, audio_path, on_complete=None, progress_callback=None):
        """
        Play an audio file and call on_complete when finished.

        Uses pygame for cross-platform audio playback. A new play_audio()
        or stop() invalidates the previous playback, whose on_complete is
        dropped (avoids spurious auto-advance).

        progress_callback(pos_ms) is called ~30 times/second from the
        playback thread with the current position in milliseconds —
        used to drive real-time lip-sync and subtitles. The timeline is a
        wall-clock anchor (pygame's get_pos() can drift on MP3), so the
        mouth stays locked to the spoken words. It must not touch tkinter
        directly (schedule via root.after).
        """
        with self._token_lock:
            self._play_token += 1
            my_token = self._play_token

        if not audio_path or not os.path.exists(audio_path):
            if on_complete:
                on_complete()
            return

        self._playing = True
        self._stop_flag = False

        def worker():
            try:
                import pygame
                pygame.mixer.init()
                pygame.mixer.music.load(audio_path)
                pygame.mixer.music.play()
                # Wall-clock anchor (+ small output-latency compensation)
                start_time = time.time()

                while pygame.mixer.music.get_busy() and not self._stop_flag:
                    if progress_callback is not None:
                        try:
                            pos = (time.time() - start_time) * 1000.0 - 60.0
                            if pos >= 0:
                                progress_callback(float(pos))
                        except Exception:
                            pass
                    pygame.time.Clock().tick(30)

                pygame.mixer.music.stop()
            except Exception as e:
                print(f"[Audio Play Error] {_sanitize_error(e)}")
            finally:
                with self._token_lock:
                    still_current = (my_token == self._play_token)
                if still_current:
                    self._playing = False
                    if on_complete:
                        on_complete()

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

    def stop(self):
        """Stop current audio playback and invalidate pending completions."""
        with self._token_lock:
            self._play_token += 1
        self._stop_flag = True
        self._playing = False
        try:
            import pygame
            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
        except Exception:
            pass

    @property
    def is_playing(self):
        return self._playing

    def cleanup(self):
        """Clean up temp files and cache."""
        self.stop()
        with self._cache_lock:
            self._cache.clear()
            self._pending.clear()
        try:
            import shutil
            shutil.rmtree(self._temp_dir, ignore_errors=True)
        except Exception:
            pass
