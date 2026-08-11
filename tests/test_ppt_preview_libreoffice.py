"""
Tests for PPTPreview LibreOffice-only engine — detection, conversion,
timeout fallback, render errors, export dispatch.
"""
import os
import sys
import subprocess
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ppt_preview import PPTPreview, LIBREOFFICE_CANDIDATES


class TestLibreOfficeDetection:
    """Probing soffice.exe locations."""

    def test_detect_missing_returns_none(self, monkeypatch):
        """When nothing exists, _detect_libreoffice returns None."""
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


class TestLibreOfficeExport:
    """_export_via_libreoffice conversion + rendering."""

    def _make_preview(self, tmp_path, soffice="C:/fake/soffice.exe"):
        preview = PPTPreview.__new__(PPTPreview)  # bypass __init__
        preview.engine = "libreoffice" if soffice else None
        preview._soffice = soffice
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}
        return preview

    def test_successful_conversion(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path)

        def fake_run(args, **kwargs):
            assert args[0] == "C:/fake/soffice.exe"
            assert "--headless" in args
            assert "--convert-to" in args
            assert "pdf" in args
            from PIL import Image
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(tmp_path, "deck.pdf"))
            return MagicMock(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)

        import types
        fake_doc = _FakeFitzDoc([_FakePage(), _FakePage(), _FakePage()])
        fitz_mod = types.SimpleNamespace(Matrix=lambda a, b: None, open=lambda p: fake_doc)
        monkeypatch.setitem(sys.modules, "fitz", fitz_mod)

        paths = preview._export_via_libreoffice(sample_pptx)
        assert len(paths) == 3
        for i, p in paths.items():
            assert os.path.exists(p)
        assert fake_doc.closed

    def test_conversion_timeout_raises(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path)

        def timeout_run(args, **kwargs):
            raise subprocess.TimeoutExpired(cmd=args, timeout=120)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", timeout_run)
        with pytest.raises(OSError):
            preview._export_via_libreoffice(sample_pptx)

    def test_conversion_failure_raises(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path)

        def fail_run(args, **kwargs):
            return MagicMock(returncode=1)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fail_run)
        with pytest.raises(OSError):
            preview._export_via_libreoffice(sample_pptx)

    def test_pdf_not_created_raises(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path)

        def no_pdf_run(args, **kwargs):
            return MagicMock(returncode=0)  # but no deck.pdf written

        monkeypatch.setattr("core.ppt_preview.subprocess.run", no_pdf_run)
        with pytest.raises(OSError):
            preview._export_via_libreoffice(sample_pptx)

    def test_render_error_raises(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path)

        def fake_run(args, **kwargs):
            from PIL import Image
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(tmp_path, "deck.pdf"))
            return MagicMock(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)

        import types
        class BoomDoc:
            def __iter__(self):
                raise RuntimeError("render boom")
            def close(self):
                pass

        fitz_mod = types.SimpleNamespace(Matrix=lambda a, b: None, open=lambda p: BoomDoc())
        monkeypatch.setitem(sys.modules, "fitz", fitz_mod)

        with pytest.raises(OSError):
            preview._export_via_libreoffice(sample_pptx)

    def test_no_soffice_raises(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path, soffice=None)
        with pytest.raises(OSError):
            preview._export_via_libreoffice(sample_pptx)

    def test_fitz_missing_raises(self, monkeypatch, sample_pptx, tmp_path):
        preview = self._make_preview(tmp_path)

        def fake_run(args, **kwargs):
            from PIL import Image
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(tmp_path, "deck.pdf"))
            return MagicMock(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)
        monkeypatch.delitem(sys.modules, "fitz", raising=False)
        import builtins
        real_import = builtins.__import__

        def broken_import(name, *a, **kw):
            if name == "fitz":
                raise ImportError("no fitz")
            return real_import(name, *a, **kw)

        monkeypatch.setattr(builtins, "__import__", broken_import)
        with pytest.raises(OSError):
            preview._export_via_libreoffice(sample_pptx)


class TestExportAllDispatch:
    """export_all should dispatch to the LibreOffice engine only."""

    def test_dispatch_libreoffice(self, monkeypatch, sample_pptx, tmp_path):
        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}
        preview._soffice = "C:/fake/soffice.exe"

        def fake_run(args, **kwargs):
            from PIL import Image
            Image.new("RGB", (100, 60), "white").save(
                os.path.join(tmp_path, "deck.pdf"))
            return MagicMock(returncode=0)

        monkeypatch.setattr("core.ppt_preview.subprocess.run", fake_run)

        import types
        fake_doc = _FakeFitzDoc([_FakePage()])
        fitz_mod = types.SimpleNamespace(Matrix=lambda a, b: None, open=lambda p: fake_doc)
        monkeypatch.setitem(sys.modules, "fitz", fitz_mod)

        paths = preview.export_all(sample_pptx)
        assert len(paths) == 1

    def test_dispatch_no_engine_raises(self, monkeypatch, sample_pptx, tmp_path):
        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = None
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}
        with pytest.raises(OSError):
            preview.export_all(sample_pptx)

    def test_dispatch_invalid_file_raises_before_engine(self, monkeypatch, tmp_path):
        """Even with an engine, invalid files must be rejected first."""
        preview = PPTPreview.__new__(PPTPreview)
        preview.engine = "libreoffice"
        preview._soffice = "C:/fake/soffice.exe"
        preview._lock = __import__("threading").Lock()
        preview._out_dir = str(tmp_path)
        preview._cache = {}
        preview._paths = {}
        with pytest.raises((FileNotFoundError, ValueError)):
            preview.export_all("does_not_exist.pptx")


class _FakePage:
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
