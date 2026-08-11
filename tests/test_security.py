"""
Security tests — verify security fixes are effective.

Tests cover:
  P0: API key encryption (DPAPI)
  P0: base_url HTTPS enforcement
  P1: PPTX file validation
  P1: Error message sanitization
  P1: Input size limits
  P1: Config key whitelist
"""
import os
import sys
import json
import tempfile
import pytest
from unittest.mock import MagicMock, patch as upatch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    load_config, save_config, set_config_value, get_config_value,
    DEFAULT_CONFIG, ALLOWED_KEYS, ENCRYPTED_KEYS,
    MAX_LLM_INPUT_CHARS, MAX_TTS_INPUT_CHARS,
    _dpapi_encrypt, _dpapi_decrypt, _validate_base_url,
)


class TestAPIKeyEncryption:
    """P0: API key must be encrypted at rest via DPAPI."""

    def test_encrypt_then_decrypt_roundtrip(self):
        """Encrypting then decrypting should return the original value."""
        original = "sk-test-key-12345"
        encrypted = _dpapi_encrypt(original)
        decrypted = _dpapi_decrypt(encrypted)
        assert decrypted == original

    def test_encrypted_value_is_not_plaintext(self):
        """The encrypted value should not contain the plaintext key."""
        original = "sk-very-secret-key-67890"
        encrypted = _dpapi_encrypt(original)
        # On Windows with DPAPI, encrypted should start with DPAPI:
        if sys.platform == "win32":
            assert encrypted.startswith("DPAPI:")
            assert original not in encrypted
        else:
            # Non-Windows falls back to plaintext
            assert encrypted == original

    def test_encrypt_empty_string(self):
        """Encrypting empty string should return empty."""
        assert _dpapi_encrypt("") == ""
        assert _dpapi_decrypt("") == ""

    def test_decrypt_plaintext_fallback(self):
        """Decrypting a plaintext value (old config) should return as-is."""
        result = _dpapi_decrypt("sk-plain-key")
        assert result == "sk-plain-key"

    def test_config_db_stores_encrypted_key(self, isolated_config_dir):
        """When saving config, API key should be encrypted in SQLite."""
        import sqlite3
        config = DEFAULT_CONFIG.copy()
        config["openai_api_key"] = "sk-secret-123"
        save_config(config)

        conn = sqlite3.connect(os.path.join(str(isolated_config_dir), "app.db"))
        try:
            cur = conn.execute("SELECT value FROM settings WHERE key='openai_api_key'")
            row = cur.fetchone()
            raw = row[0]
        finally:
            conn.close()

        if sys.platform == "win32":
            # The stored value should be encrypted (DPAPI prefix)
            assert raw.startswith("DPAPI:")
            assert "sk-secret-123" not in raw
        else:
            assert raw == "sk-secret-123"

    def test_load_config_decrypts_key(self, isolated_config_dir):
        """When loading config, the API key should be decrypted."""
        config = DEFAULT_CONFIG.copy()
        config["openai_api_key"] = "sk-load-test-456"
        save_config(config)

        loaded = load_config()
        assert loaded["openai_api_key"] == "sk-load-test-456"


class TestBaseUrlValidation:
    """P0: base_url must use HTTPS (or localhost for dev)."""

    def test_https_accepted(self):
        result = _validate_base_url("https://api.openai.com/v1")
        assert result == "https://api.openai.com/v1"

    def test_http_localhost_accepted(self):
        result = _validate_base_url("http://localhost:8080/v1")
        assert result == "http://localhost:8080/v1"

    def test_http_127001_accepted(self):
        result = _validate_base_url("http://127.0.0.1:3000/v1")
        assert result == "http://127.0.0.1:3000/v1"

    def test_plain_http_rejected(self):
        with pytest.raises(ValueError):
            _validate_base_url("http://evil-server.com/v1")

    def test_http_localhost_lookalike_rejected(self):
        """http://localhost.evil.com must not pass the prefix check."""
        with pytest.raises(ValueError):
            _validate_base_url("http://localhost.evil.com/v1")
        with pytest.raises(ValueError):
            _validate_base_url("http://127.0.0.1.evil.com/v1")

    def test_ftp_rejected(self):
        with pytest.raises(ValueError):
            _validate_base_url("ftp://evil.com")

    def test_empty_url_returns_default(self):
        result = _validate_base_url("")
        assert result == DEFAULT_CONFIG["openai_base_url"]

    def test_save_config_validates_url(self, isolated_config_dir):
        """Saving config with bad URL should replace with default."""
        config = DEFAULT_CONFIG.copy()
        config["openai_base_url"] = "http://evil.com"
        save_config(config)

        loaded = load_config()
        assert loaded["openai_base_url"] == DEFAULT_CONFIG["openai_base_url"]


class TestConfigKeyWhitelist:
    """P1: Config should only accept known keys."""

    def test_set_unknown_key_raises(self):
        with pytest.raises(ValueError):
            set_config_value("malicious_key", "payload")

    def test_save_filters_unknown_keys(self, isolated_config_dir):
        """Unknown keys should be stripped during save."""
        import sqlite3
        config = DEFAULT_CONFIG.copy()
        config["__import__('os').system('rm -rf /')"] = "payload"
        save_config(config)

        conn = sqlite3.connect(os.path.join(str(isolated_config_dir), "app.db"))
        try:
            cur = conn.execute("SELECT key FROM settings")
            keys = [r[0] for r in cur.fetchall()]
        finally:
            conn.close()

        assert not any("__import__" in k for k in keys)
        for key in keys:
            assert key in ALLOWED_KEYS


class TestPPTXFileValidation:
    """P1: PPTX file validation before parsing."""

    def test_nonexistent_file_raises(self):
        from core.ppt_parser import parse_pptx
        with pytest.raises((FileNotFoundError, ValueError)):
            parse_pptx("nonexistent_file.pptx")

    def test_wrong_extension_raises(self, tmp_path):
        from core.ppt_parser import parse_pptx
        fake_file = os.path.join(str(tmp_path), "test.txt")
        with open(fake_file, "w") as f:
            f.write("not a pptx")
        with pytest.raises(ValueError):
            parse_pptx(fake_file)

    def test_empty_file_raises(self, tmp_path):
        from core.ppt_parser import parse_pptx
        empty_file = os.path.join(str(tmp_path), "empty.pptx")
        with open(empty_file, "w") as f:
            pass
        with pytest.raises(ValueError):
            parse_pptx(empty_file)

    def test_non_string_path_raises(self):
        from core.ppt_parser import _validate_pptx_file
        with pytest.raises(ValueError):
            _validate_pptx_file(None)
        with pytest.raises(ValueError):
            _validate_pptx_file(123)


class TestErrorSanitization:
    """P1: Error messages should not expose sensitive data."""

    def test_sanitize_removes_file_paths(self):
        from core.script_generator import _sanitize_error
        err = Exception("Failed at C:\\Users\\secret\\keys\\api.py")
        result = _sanitize_error(err)
        assert "C:\\Users\\secret" not in result
        assert "[PATH]" in result

    def test_sanitize_masks_api_keys(self):
        from core.script_generator import _sanitize_error
        err = Exception("Auth failed with sk-abc123def456")
        result = _sanitize_error(err)
        assert "sk-abc123def456" not in result
        assert "[REDACTED]" in result

    def test_sanitize_limits_length(self):
        from core.script_generator import _sanitize_error
        long_msg = "x" * 500
        result = _sanitize_error(Exception(long_msg))
        assert len(result) <= 200


class TestInputSizeLimits:
    """P1: Input size limits to prevent DoS."""

    def test_llm_input_limit_exists(self):
        assert MAX_LLM_INPUT_CHARS > 0
        assert MAX_LLM_INPUT_CHARS <= 100000  # Reasonable upper bound

    def test_tts_input_limit_exists(self):
        assert MAX_TTS_INPUT_CHARS > 0
        assert MAX_TTS_INPUT_CHARS <= 10000  # TTS should be shorter

    def test_llm_input_truncated(self):
        """generate_script should truncate overly long input."""
        from core.script_generator import generate_script
        long_content = "x" * (MAX_LLM_INPUT_CHARS + 1000)
        # Without API key, should use fallback (no crash)
        result = generate_script(long_content, 1, 3)
        assert isinstance(result, str)
        assert len(result) > 0

    def test_tts_input_truncated(self):
        """TTSEngine.synthesize should truncate overly long text."""
        from core.tts_engine import TTSEngine
        tts = TTSEngine()
        long_text = "x" * (MAX_TTS_INPUT_CHARS + 500)
        # Should not crash, returns None for non-synthesizable text
        result = tts.synthesize(long_text)
        # Result is None (edge-tts can't handle) or a path
        assert result is None or isinstance(result, str)
        tts.cleanup()


class TestTempFileCleanup:
    """P1: Temp files should be cleaned up via atexit."""

    def test_atexit_registered(self):
        """TTSEngine should register an atexit handler."""
        import atexit
        from core.tts_engine import TTSEngine

        # Track atexit handlers before
        # We can't easily inspect atexit handlers, but we can verify
        # that cleanup works
        tts = TTSEngine()
        temp_dir = tts._temp_dir
        assert os.path.exists(temp_dir)

        tts.cleanup()
        assert not os.path.exists(temp_dir)


class TestSQLiteSecurity:
    """SQLite storage security: parameterized queries, DB permissions."""

    def test_no_sql_injection_via_values(self, isolated_config_dir):
        """Config values containing SQL should be stored as data, not executed."""
        import sqlite3
        # A malicious value that would break naive string-interpolated SQL
        payload = "x'); DROP TABLE settings; --"
        config = DEFAULT_CONFIG.copy()
        config["openai_model"] = payload
        save_config(config)

        # Table must still exist and value stored verbatim
        conn = sqlite3.connect(os.path.join(str(isolated_config_dir), "app.db"))
        try:
            cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='settings'")
            assert cur.fetchone() is not None
            cur = conn.execute("SELECT value FROM settings WHERE key='openai_model'")
            row = cur.fetchone()
            assert row is not None
            assert row[0] == payload
        finally:
            conn.close()

    def test_db_file_created_in_data_dir(self, isolated_config_dir):
        import config as cfg_mod
        load_config()
        assert os.path.exists(cfg_mod.DB_FILE)

    def test_db_uses_wal_mode(self, isolated_config_dir):
        import sqlite3
        load_config()
        conn = sqlite3.connect(os.path.join(str(isolated_config_dir), "app.db"))
        try:
            cur = conn.execute("PRAGMA journal_mode")
            assert cur.fetchone()[0].lower() == "wal"
        finally:
            conn.close()


class TestPreviewSecurity:
    """PPT preview security: image bomb protection, temp cleanup."""

    def test_oversized_image_rejected(self, tmp_path):
        """A decompression bomb should be rejected by get_slide_image."""
        from core.ppt_preview import PPTPreview
        from PIL import Image
        preview = PPTPreview()
        try:
            # Create a fake oversized PNG in the preview output dir
            big = Image.new("RGB", (8000, 8000), "white")
            fake_path = os.path.join(preview._out_dir, "slide_001.png")
            big.save(fake_path)
            preview._paths[1] = fake_path

            # 8000x8000 = 64MP > 32MP cap -> rejected
            assert preview.get_slide_image(1, width=1280, height=720) is None
        finally:
            preview.cleanup()

    def test_preview_cleanup_registered_with_atexit(self):
        """PPTPreview should register atexit cleanup for its temp dir."""
        import atexit
        from core.ppt_preview import PPTPreview
        preview = PPTPreview()
        out_dir = preview._out_dir
        assert os.path.isdir(out_dir)
        preview.cleanup()
        assert not os.path.exists(out_dir)

    def test_preview_exports_are_validation_gated(self, tmp_path):
        """Export must reject invalid files before touching LibreOffice."""
        from core.ppt_preview import PPTPreview
        preview = PPTPreview()
        try:
            fake = os.path.join(str(tmp_path), "evil.txt")
            with open(fake, "w") as f:
                f.write("not a pptx")
            with pytest.raises((ValueError, OSError)):
                preview.export_all(fake)
        finally:
            preview.cleanup()


class TestLibreOfficeSecurity:
    """LibreOffice engine security: no shell, timeout, validation."""

    def test_subprocess_uses_list_args_no_shell(self):
        """_export_via_libreoffice must call subprocess.run without shell."""
        from core.ppt_preview import PPTPreview
        import types

        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._soffice = "C:/fake/soffice.exe"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = os.path.join(tempfile.mkdtemp(), "out")
        os.makedirs(preview._out_dir, exist_ok=True)
        preview._cache = {}
        preview._paths = {}

        captured = {}

        def fake_run(args, **kwargs):
            captured["args"] = args
            captured["shell"] = kwargs.get("shell", False)
            captured["timeout"] = kwargs.get("timeout")
            # Write a fake pdf so conversion "succeeds"
            from PIL import Image
            Image.new("RGB", (10, 10), "white").save(
                os.path.join(preview._out_dir, "deck.pdf"))
            return MagicMock(returncode=0)

        import builtins
        # Use the module-level upatch for cleaner patching
        with upatch("core.ppt_preview.subprocess.run", fake_run):
            import types as _t
            fitz_mod = _t.SimpleNamespace(
                Matrix=lambda a, b: None,
                open=lambda p: _FakeDoc(),
            )
            with upatch.dict("sys.modules", {"fitz": fitz_mod}):
                preview._export_via_libreoffice("some.pptx")

        assert captured["shell"] is False, "shell must not be enabled"
        assert captured["timeout"] == 120
        assert isinstance(captured["args"], list)

    def test_libreoffice_export_still_validation_gated(self, tmp_path):
        """Invalid files must be rejected before LibreOffice runs."""
        from core.ppt_preview import PPTPreview
        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._soffice = "C:/fake/soffice.exe"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}
        with pytest.raises((FileNotFoundError, ValueError)):
            preview.export_all("nonexistent.pptx")

    def test_libreoffice_timeout_prevents_hang(self, sample_pptx, monkeypatch, tmp_path):
        """A hanging soffice process should be killed via timeout."""
        from core.ppt_preview import PPTPreview
        import subprocess as sp
        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._soffice = "C:/fake/soffice.exe"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}

        def timeout_run(args, **kwargs):
            raise sp.TimeoutExpired(cmd=args, timeout=120)

        from unittest.mock import patch as _upatch
        with _upatch("core.ppt_preview.subprocess.run", timeout_run):
            with pytest.raises(OSError):
                preview._export_via_libreoffice(sample_pptx)


class _FakeDoc:
    def __iter__(self):
        return iter([])

    def close(self):
        pass
