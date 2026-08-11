"""
Tests for core/script_generator.py — script generation & fallback logic.
"""
import os
import sys
from unittest.mock import patch, MagicMock

from core.script_generator import (
    generate_script,
    generate_all_scripts,
    _fallback_script,
    SYSTEM_PROMPT,
    USER_TEMPLATE,
)


class TestFallbackScript:

    def test_first_page_has_greeting(self):
        script = _fallback_script("[标题] 测试\n[正文]\n  - 内容A", 1, 5)
        assert "各位好" in script

    def test_last_page_has_closing(self):
        script = _fallback_script("[标题] 结尾\n[正文]\n  - 总结", 5, 5)
        assert "感谢" in script

    def test_middle_page_has_transition(self):
        script = _fallback_script("[标题] 中间\n[正文]\n  - 数据", 3, 5)
        assert "下一页" in script

    def test_strips_marker_lines(self):
        """Lines starting with [ should not appear in the spoken script."""
        script = _fallback_script("[标题] 标题\n[正文]\n  - 实际内容", 1, 3)
        assert "实际内容" in script
        assert "[标题]" not in script
        assert "[正文]" not in script

    def test_empty_content(self):
        script = _fallback_script("", 2, 5)
        # Should still produce something without crashing
        assert isinstance(script, str)
        assert len(script) > 0

    def test_uses_punctuation_not_period(self):
        """Fallback should join with Chinese punctuation."""
        script = _fallback_script("[正文]\n  - 内容A", 1, 3)
        # Should end with Chinese period
        assert script.rstrip().endswith("。")


class TestGenerateScriptFallback:

    def test_returns_fallback_without_api_key(self, clean_config):
        """When no API key is configured, should use _fallback_script."""
        result = generate_script("[标题] 测试\n[正文]\n  - 内容", 1, 3)
        assert isinstance(result, str)
        assert len(result) > 0
        # Should contain fallback markers
        assert "各位好" in result or "内容" in result

    def test_fallback_with_empty_content(self, clean_config):
        result = generate_script("", 2, 5)
        assert isinstance(result, str)
        assert len(result) > 0


class TestGenerateScriptWithAPI:

    def test_calls_openai_client(self, clean_config):
        """When API key is set, should call the OpenAI client."""
        clean_config.set_config_value("openai_api_key", "sk-fake-key")

        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(message=MagicMock(content="这是LLM生成的讲解词。")
            )
        ]

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_response

        # Build a fake openai module — the code does `from openai import OpenAI`
        fake_openai = MagicMock()
        fake_openai.OpenAI = MagicMock(return_value=mock_client)

        with patch.dict("sys.modules", {"openai": fake_openai}):
            result = generate_script("[标题] 测试", 1, 3)

        assert result == "这是LLM生成的讲解词。"
        fake_openai.OpenAI.assert_called_once()
        mock_client.chat.completions.create.assert_called_once()

    def test_api_error_falls_back_to_template(self, clean_config):
        """If the OpenAI call raises, should fall back to _fallback_script."""
        clean_config.set_config_value("openai_api_key", "sk-fake-key")

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("API Error")

        fake_openai = MagicMock()
        fake_openai.OpenAI = MagicMock(return_value=mock_client)

        with patch.dict("sys.modules", {"openai": fake_openai}):
            result = generate_script("[标题] 测试\n[正文]\n  - 内容", 1, 3)

        # Should still return a string (the fallback)
        assert isinstance(result, str)
        assert len(result) > 0
        assert "各位好" in result or "内容" in result


class TestGenerateAllScripts:

    def test_generates_for_all_slides(self, clean_config):
        slides = [
            {"index": 1, "raw_text": "[标题] 第一页\n[正文]\n  - 内容A"},
            {"index": 2, "raw_text": "[标题] 第二页\n[正文]\n  - 内容B"},
            {"index": 3, "raw_text": "[标题] 第三页\n[正文]\n  - 内容C"},
        ]
        results = generate_all_scripts(slides)
        assert len(results) == 3
        assert results[0]["index"] == 1
        assert results[1]["index"] == 2
        assert results[2]["index"] == 3
        for r in results:
            assert isinstance(r["script"], str)
            assert len(r["script"]) > 0

    def test_progress_callback_called(self, clean_config):
        slides = [
            {"index": 1, "raw_text": "内容1"},
            {"index": 2, "raw_text": "内容2"},
        ]
        progress_calls = []
        generate_all_scripts(slides, progress_callback=lambda c, t: progress_calls.append((c, t)))
        assert progress_calls == [(1, 2), (2, 2)]

    def test_empty_slides_returns_empty(self, clean_config):
        results = generate_all_scripts([])
        assert results == []

    def test_first_slide_greeting_last_slide_closing(self, clean_config):
        slides = [
            {"index": 1, "raw_text": "[正文]\n  - A"},
            {"index": 2, "raw_text": "[正文]\n  - B"},
        ]
        results = generate_all_scripts(slides)
        assert "各位好" in results[0]["script"]
        assert "感谢" in results[1]["script"]
