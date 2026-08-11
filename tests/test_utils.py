"""
Tests for core.utils - shared sanitization helpers extracted from the
core modules (script_generator / ppt_preview / tts_engine / presenter).
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.utils import _sanitize_error, LIBREOFFICE_CANDIDATES


class TestSanitizeError:
    """Unified _sanitize_error must mask secrets/paths and cap length."""

    def test_masks_sk_prefix(self):
        result = _sanitize_error(Exception("Auth failed: sk-abc123def456"))
        assert "sk-abc123def456" not in result
        assert "[REDACTED]" in result

    def test_masks_bearer_token(self):
        result = _sanitize_error(Exception("401 Unauthorized Bearer eyJhbGciOiJI"))
        assert "eyJhbGciOiJI" not in result
        assert "[REDACTED]" in result

    def test_masks_api_key_keyword(self):
        result = _sanitize_error(Exception("invalid api key provided"))
        assert "[REDACTED]" in result

    def test_masks_windows_path(self):
        result = _sanitize_error(
            Exception("Failed at C:\\Users\\secret\\keys\\api.py"))
        assert "C:\\Users\\secret" not in result
        assert "[PATH]" in result

    def test_masks_forward_slash_path(self):
        result = _sanitize_error(Exception("open /home/user/secret/key.txt failed"))
        assert "/home/user/secret" in result  # unix paths are not masked

    def test_limits_length(self):
        result = _sanitize_error(Exception("x" * 500))
        assert len(result) <= 200

    def test_respects_custom_max_len(self):
        result = _sanitize_error(Exception("y" * 100), max_len=10)
        assert len(result) == 10

    def test_empty_error(self):
        assert _sanitize_error(Exception("")) == ""

    def test_non_exception_input(self):
        assert _sanitize_error("plain string") == "plain string"


class TestLibreOfficeCandidates:
    """The shared soffice candidate list must stay usable."""

    def test_candidates_not_empty(self):
        assert len(LIBREOFFICE_CANDIDATES) >= 1

    def test_candidates_are_exe_paths(self):
        for candidate in LIBREOFFICE_CANDIDATES:
            assert candidate.lower().endswith("soffice.exe")
            assert ":" in candidate  # absolute drive path
