"""
Tests for core/ppt_preview.py — LibreOffice-only engine: detection,
conversion, caching, fallback. No Office / COM dependency.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ppt_preview import PPTPreview


class FakePixmap:
    def save(self, path):
        from PIL import Image
        Image.new("RGB", (100, 60), "white").save(path)


class FakePage:
    def get_pixmap(self, **kwargs):
        return FakePixmap()


class FakeFitzDoc:
    def __init__(self, pages):
        self._pages = pages
        self.closed = False

    def __iter__(self):
        return iter(self._pages)

    def close(self):
        self.closed = True


class TestComAvailability:
    def test_init_creates_temp_dir(self):
        preview = PPTPreview()
        try:
            assert preview._out_dir is not None
            assert os.path.isdir(preview._out_dir)
        finally:
            preview.cleanup()

    def test_cleanup_removes_temp_dir(self):
        preview = PPTPreview()
        out_dir = preview._out_dir
        assert os.path.isdir(out_dir)
        preview.cleanup()
        assert not os.path.exists(out_dir)

    def test_is_available_false_without_soffice(self, monkeypatch):
        """Without soffice detected, is_available() must be False."""
        monkeypatch.setattr("core.ppt_preview.LIBREOFFICE_CANDIDATES", ())
        monkeypatch.setattr("core.ppt_preview.shutil.which", lambda _: None)
        preview = PPTPreview()
        try:
            assert preview.engine is None
            assert not preview.is_available()
        finally:
            preview.cleanup()


class TestLibreOfficeDetection:
    def test_detect_missing_returns_none(self, monkeypatch):
        monkeypatch.setattr("core.ppt_preview.LIBREOFFICE_CANDIDATES", ())
        monkeypatch.setattr("core.ppt_preview.shutil.which", lambda _: None)
        assert PPTPreview._detect_libreoffice() is None

    def test_detect_finds_candidate(self, monkeypatch, tmp_path):
        fake = tmp_path / "soffice.exe"
        fake.write_bytes(b"")
        monkeypatch.setattr("core.ppt_preview.LIBREOFFICE_CANDIDATES", (str(fake),))
        assert PPTPreview._detect_libreoffice() == str(fake)

    def test_detect_falls_back_to_which(self, monkeypatch):
        monkeypatch.setattr("core.ppt_preview.LIBREOFFICE_CANDIDATES", ())
        monkeypatch.setattr("core.ppt_preview.shutil.which", lambda _: "C:/fake/soffice.exe")
        assert PPTPreview._detect_libreoffice() == "C:/fake/soffice.exe"


class TestExportAll:
    def _make_preview(self, tmp_path, soffice="C:/fake/soffice.exe"):
        preview = PPTPreview.__new__(PPTPreview)  # bypass __init__
        preview.engine = "libreoffice" if soffice else None
        preview._soffice = soffice
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}
        return preview

    def _mock_soffice(self, monkeypatch, preview, pages=3):
        """Mock subprocess.run + fitz so export uses the fake pipeline."""
        import types

        def fake_run(args, **kwargs):
            assert args[0] == preview._soffice
            assert "--headless" in args
            assert "--convert-to" in args
            assert "pdf" in args
            from PIL import Image
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(preview._out_dir, "deck.pdf"))
            return types.SimpleNamespace(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)

        fake_doc = FakeFitzDoc([FakePage() for _ in range(pages)])
        fitz_mod = types.SimpleNamespace(
            Matrix=lambda a, b: None, open=lambda p: fake_doc)
        monkeypatch.setitem(sys.modules, "fitz", fitz_mod)
        return fake_doc

    def test_export_all_returns_paths(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path)
        fake_doc = self._mock_soffice(monkeypatch, preview, pages=3)

        paths = preview.export_all(sample_pptx)
        assert len(paths) == 3
        for idx, path in paths.items():
            assert os.path.exists(path)
            assert os.path.basename(path).startswith(f"slide_{idx:03d}")
        assert fake_doc.closed

    def test_export_all_fails_without_engine(self, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path, soffice=None)
        with pytest.raises(OSError):
            preview.export_all(sample_pptx)

    def test_export_all_invalid_file_raises(self, tmp_path):
        preview = self._make_preview(tmp_path)
        with pytest.raises((FileNotFoundError, ValueError)):
            preview.export_all("nonexistent.pptx")

    def test_export_conversion_timeout_raises(self, monkeypatch, sample_pptx, tmp_path):
        import subprocess
        preview = self._make_preview(tmp_path)

        def timeout_run(args, **kwargs):
            raise subprocess.TimeoutExpired(cmd=args, timeout=120)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", timeout_run)
        with pytest.raises(OSError):
            preview.export_all(sample_pptx)

    def test_export_conversion_failure_raises(self, monkeypatch, sample_pptx, tmp_path):
        import types
        preview = self._make_preview(tmp_path)

        def fail_run(args, **kwargs):
            return types.SimpleNamespace(returncode=1)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fail_run)
        with pytest.raises(OSError):
            preview.export_all(sample_pptx)


class TestSlideImage:
    def test_get_slide_image_returns_none_when_no_export(self):
        preview = PPTPreview()
        try:
            assert preview.get_slide_image(1) is None
        finally:
            preview.cleanup()

    def test_get_slide_image_returns_image_after_export(self, monkeypatch,
                                                        sample_pptx, tmp_path):
        from PIL import Image
        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._soffice = "C:/fake/soffice.exe"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}

        import types
        def fake_run(args, **kwargs):
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(preview._out_dir, "deck.pdf"))
            return types.SimpleNamespace(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)
        fake_doc = FakeFitzDoc([FakePage()])
        fitz_mod = types.SimpleNamespace(
            Matrix=lambda a, b: None, open=lambda p: fake_doc)
        monkeypatch.setitem(sys.modules, "fitz", fitz_mod)

        preview.export_all(sample_pptx)
        img = preview.get_slide_image(1, width=640, height=360)
        assert img is not None
        assert isinstance(img, Image.Image)
        assert img.width <= 640
        # Cached on second call
        img2 = preview.get_slide_image(1, width=640, height=360)
        assert img2 is img

    def test_fit_image_preserves_aspect(self):
        from PIL import Image
        img = Image.new("RGB", (800, 400), "blue")
        fitted = PPTPreview._fit_image(img, 400, 400)
        assert fitted.width == 400
        assert fitted.height == 200

    def test_small_image_upscaled_to_fit(self):
        """Small images are upscaled to fill the target area (preview fill)."""
        from PIL import Image
        img = Image.new("RGB", (100, 50), "blue")
        fitted = PPTPreview._fit_image(img, 640, 480)
        assert fitted.width == 640
        assert fitted.height == 320

    def test_same_size_image_returned_unchanged(self):
        from PIL import Image
        img = Image.new("RGB", (100, 50), "blue")
        fitted = PPTPreview._fit_image(img, 100, 50)
        assert fitted is img
