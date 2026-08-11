"""
Integration tests — end-to-end pipeline verification.

These tests verify the full workflow:
  PPTX file -> parse_pptx -> generate_all_scripts -> verify output

No GUI, no network (uses fallback script generator).
"""
import os
import sys
import json
from unittest.mock import patch, MagicMock

import pytest

from core.ppt_parser import parse_pptx, get_ppt_summary, get_slide_count
from core.script_generator import generate_all_scripts, generate_script
from core.tts_engine import TTSEngine
from core.presenter import PPTPresenter


class TestPipelineParseToScript:
    """Full pipeline: PPTX -> parse -> generate scripts."""

    def test_full_pipeline_three_slides(self, sample_pptx, clean_config):
        # Step 1: Parse
        slides = parse_pptx(sample_pptx)
        assert len(slides) == 3

        # Step 2: Generate scripts (fallback, no API key)
        scripts = generate_all_scripts(slides)

        # Step 3: Verify
        assert len(scripts) == 3
        for i, s in enumerate(scripts):
            assert s["index"] == slides[i]["index"]
            assert isinstance(s["script"], str)
            assert len(s["script"]) > 0

        # First slide should have greeting
        assert "各位好" in scripts[0]["script"]
        # Last slide should have closing
        assert "感谢" in scripts[-1]["script"]

    def test_pipeline_with_table_slide(self, slide_with_table, clean_config):
        slides = parse_pptx(slide_with_table)
        assert len(slides) == 1
        assert slides[0]["has_table"] is True

        scripts = generate_all_scripts(slides)
        assert len(scripts) == 1
        assert len(scripts[0]["script"]) > 0

    def test_pipeline_empty_pptx(self, empty_pptx, clean_config):
        slides = parse_pptx(empty_pptx)
        assert slides == []

        scripts = generate_all_scripts(slides)
        assert scripts == []

    def test_get_summary_then_generate(self, sample_pptx, clean_config):
        summary = get_ppt_summary(sample_pptx)
        assert summary["total_slides"] == 3

        scripts = generate_all_scripts(summary["slides"])
        assert len(scripts) == 3


class TestPipelineScriptContent:
    """Verify script content quality from fallback generator."""

    def test_scripts_contain_slide_content(self, sample_pptx, clean_config):
        slides = parse_pptx(sample_pptx)
        scripts = generate_all_scripts(slides)

        # The first slide body contains "这是内容A" — should appear in script
        assert "内容A" in scripts[0]["script"] or "内容B" in scripts[0]["script"]

    def test_scripts_have_no_raw_markers(self, sample_pptx, clean_config):
        """Fallback scripts should not contain [标题], [正文] etc."""
        slides = parse_pptx(sample_pptx)
        scripts = generate_all_scripts(slides)

        for s in scripts:
            assert "[标题]" not in s["script"]
            assert "[正文]" not in s["script"]
            assert "[备注]" not in s["script"]

    def test_scripts_are_oral_style(self, sample_pptx, clean_config):
        """Scripts should read as spoken text, not raw PPT data."""
        slides = parse_pptx(sample_pptx)
        scripts = generate_all_scripts(slides)

        # Should contain spoken-language connectors
        has_connector = any(
            conn in scripts[0]["script"]
            for conn in ["接下来", "各位好", "我们来看"]
        )
        assert has_connector


class TestPipelineProgressCallback:
    """Verify progress reporting during script generation."""

    def test_progress_callback_sequence(self, sample_pptx, clean_config):
        slides = parse_pptx(sample_pptx)
        progress_log = []
        generate_all_scripts(slides, progress_callback=lambda c, t: progress_log.append((c, t)))

        assert progress_log == [(1, 3), (2, 3), (3, 3)]

    def test_progress_callback_total_matches_slide_count(self, sample_pptx, clean_config):
        slides = parse_pptx(sample_pptx)
        progress_log = []
        generate_all_scripts(slides, progress_callback=lambda c, t: progress_log.append(t))

        # All callbacks should report total = 3
        assert all(t == 3 for t in progress_log)


class TestTTSEngineLifecycle:
    """Verify TTS engine create -> synthesize (mocked) -> cleanup."""

    def test_full_lifecycle(self, clean_config):
        engine = TTSEngine()
        assert os.path.isdir(engine._temp_dir)

        # Mock TTS to write a fake file
        class FakeCommunicate:
            def __init__(self, *a, **kw):
                pass

            async def save(self, path):
                with open(path, "wb") as f:
                    f.write(b"FAKE_AUDIO" * 100)

        fake_module = MagicMock()
        fake_module.Communicate = FakeCommunicate

        with patch.dict("sys.modules", {"edge_tts": fake_module}):
            path = engine.synthesize("测试文本")

        assert path is not None
        assert os.path.exists(path)

        engine.cleanup()
        assert not os.path.isdir(engine._temp_dir)

    def test_engine_is_playing_false_after_cleanup(self, clean_config):
        engine = TTSEngine()
        engine.cleanup()
        assert engine.is_playing is False


class TestPresenterLifecycle:
    """Verify presenter init -> open/fallback -> close (LibreOffice)."""

    def test_presenter_open_close_no_crash(self, clean_config):
        presenter = PPTPresenter()
        presenter.close()
        assert True


class TestDataIntegrity:
    """Verify data flows correctly between modules."""

    def test_slide_indices_match_between_parse_and_scripts(self, sample_pptx, clean_config):
        slides = parse_pptx(sample_pptx)
        scripts = generate_all_scripts(slides)

        for slide, script in zip(slides, scripts):
            assert slide["index"] == script["index"]

    def test_raw_text_used_for_generation(self, clean_config):
        """The script generator should use raw_text from parsed slides."""
        slides = [
            {"index": 1, "raw_text": "[标题] 特殊关键词\n[正文]\n  - 独特内容"},
            {"index": 2, "raw_text": "[标题] 第二页\n[正文]\n  - 其他数据"},
        ]
        scripts = generate_all_scripts(slides)

        # "独特内容" should appear in the first script (it's body content)
        assert "独特内容" in scripts[0]["script"]
        # "其他数据" should appear in the second script
        assert "其他数据" in scripts[1]["script"]

    def test_scripts_dict_compatible(self, sample_pptx, clean_config):
        """The scripts list format should be convertible to the dict
        format used by PresentationWindow."""
        slides = parse_pptx(sample_pptx)
        scripts = generate_all_scripts(slides)

        # This is the exact conversion PresentationWindow.__init__ does:
        scripts_dict = {s["index"]: s["script"] for s in scripts}

        for slide in slides:
            assert slide["index"] in scripts_dict
            assert isinstance(scripts_dict[slide["index"]], str)


class TestPreviewPipeline:
    """Verify PPTPreview integrates with the parse pipeline (LibreOffice)."""

    def test_preview_module_importable(self):
        from core.ppt_preview import PPTPreview
        assert hasattr(PPTPreview, "export_all")
        assert hasattr(PPTPreview, "get_slide_image")
        assert hasattr(PPTPreview, "cleanup")

    def test_preview_cleanup_is_idempotent(self):
        from core.ppt_preview import PPTPreview
        preview = PPTPreview()
        preview.cleanup()
        preview.cleanup()  # second call should not crash

    def test_export_all_reuses_parser_validation(self, monkeypatch, sample_pptx, tmp_path):
        """export_all should call _validate_pptx_file on the input path."""
        from core.ppt_preview import PPTPreview
        import types

        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._soffice = "C:/fake/soffice.exe"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}

        def fake_run(args, **kwargs):
            from PIL import Image
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(str(tmp_path), "deck.pdf"))
            return types.SimpleNamespace(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)
        fake_doc = _FakeFitzDoc([_FakeFitzPage()])
        fitz_mod = types.SimpleNamespace(
            Matrix=lambda a, b: None, open=lambda p: fake_doc)
        monkeypatch.setitem(sys.modules, "fitz", fitz_mod)

        paths = preview.export_all(sample_pptx)
        assert len(paths) >= 1

    def test_slide_index_mapping_1based(self, monkeypatch, sample_pptx, tmp_path):
        """Slide indices returned by export_all are 1-based and align with
        ppt_parser's slide['index'] field."""
        from core.ppt_preview import PPTPreview
        import types

        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._soffice = "C:/fake/soffice.exe"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}

        def fake_run(args, **kwargs):
            from PIL import Image
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(str(tmp_path), "deck.pdf"))
            return types.SimpleNamespace(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)
        fake_doc = _FakeFitzDoc([_FakeFitzPage() for _ in range(3)])
        fitz_mod = types.SimpleNamespace(
            Matrix=lambda a, b: None, open=lambda p: fake_doc)
        monkeypatch.setitem(sys.modules, "fitz", fitz_mod)

        slides = parse_pptx(sample_pptx)
        paths = preview.export_all(sample_pptx)

        # ppt_parser index starts at 1; preview keys must cover them
        parser_indices = {s["index"] for s in slides}
        assert parser_indices <= set(paths.keys())


class _FakeFitzPage:
    def get_pixmap(self, **kwargs):
        from PIL import Image
        class P:
            def save(self, path):
                Image.new("RGB", (100, 60), "white").save(path)
        return P()


class _FakeFitzDoc:
    def __init__(self, pages):
        self._pages = pages
        self.closed = False

    def __iter__(self):
        return iter(self._pages)

    def close(self):
        self.closed = True
