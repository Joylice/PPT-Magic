"""
Tests for core/presenter.py — LibreOffice-only presentation control.

No Office / COM dependency. open_presentation uses soffice --show when
LibreOffice is available, otherwise falls back to the default system app.
"""
import os
import sys
import pytest
from unittest.mock import patch, MagicMock

from core.presenter import PPTPresenter


class TestPresenterInit:

    def test_init_detects_libreoffice(self, monkeypatch, tmp_path):
        """When soffice is found, presenter uses LibreOffice."""
        fake = tmp_path / "soffice.exe"
        fake.write_bytes(b"")
        monkeypatch.setattr("core.presenter.LIBREOFFICE_CANDIDATES", (str(fake),))
        presenter = PPTPresenter()
        assert presenter._soffice == str(fake)

    def test_init_no_soffice(self, monkeypatch):
        """Without soffice, _soffice stays None."""
        monkeypatch.setattr("core.presenter.LIBREOFFICE_CANDIDATES", ())
        monkeypatch.setattr("core.presenter.PPTPresenter._which", lambda *a: None)
        presenter = PPTPresenter()
        assert presenter._soffice is None

    def test_close_no_crash(self):
        presenter = PPTPresenter()
        presenter.close()
        assert True


class TestOpenPresentation:

    def _make_presenter(self, monkeypatch, tmp_path, with_soffice=True):
        if with_soffice:
            fake = tmp_path / "soffice.exe"
            fake.write_bytes(b"")
            monkeypatch.setattr("core.presenter.LIBREOFFICE_CANDIDATES", (str(fake),))
        else:
            monkeypatch.setattr("core.presenter.LIBREOFFICE_CANDIDATES", ())
            monkeypatch.setattr("core.presenter.PPTPresenter._which", lambda *a: None)
        return PPTPresenter()

    def test_open_with_libreoffice(self, monkeypatch, tmp_path):
        """With soffice, open_presentation launches soffice --show."""
        presenter = self._make_presenter(monkeypatch, tmp_path)
        pptx = tmp_path / "test.pptx"
        pptx.write_bytes(b"fake pptx")

        with patch("subprocess.Popen") as mock_popen:
            result = presenter.open_presentation(str(pptx))

        assert result is True
        args = mock_popen.call_args[0][0]
        assert args[0] == presenter._soffice
        assert "--show" in args

    def test_open_fallback_without_libreoffice(self, monkeypatch, tmp_path):
        """Without soffice, open_presentation uses os.startfile fallback."""
        presenter = self._make_presenter(monkeypatch, tmp_path, with_soffice=False)
        pptx = tmp_path / "test.pptx"
        pptx.write_bytes(b"fake pptx")

        with patch("os.startfile") as mock_startfile:
            result = presenter.open_presentation(str(pptx))

        if sys.platform == "win32":
            assert result is True
            mock_startfile.assert_called_once_with(str(pptx))

    def test_open_missing_file_returns_false(self, monkeypatch, tmp_path):
        presenter = self._make_presenter(monkeypatch, tmp_path)
        assert presenter.open_presentation(
            os.path.join(str(tmp_path), "nonexistent.pptx")) is False

    def test_open_libreoffice_error_falls_back(self, monkeypatch, tmp_path):
        """If soffice launch fails, fall back to os.startfile."""
        presenter = self._make_presenter(monkeypatch, tmp_path)
        pptx = tmp_path / "test.pptx"
        pptx.write_bytes(b"fake pptx")

        with patch("subprocess.Popen", side_effect=Exception("launch fail")):
            with patch("os.startfile") as mock_startfile:
                result = presenter.open_presentation(str(pptx))

        if sys.platform == "win32":
            assert result is True
            mock_startfile.assert_called_once()

    def test_fallback_returns_false_on_error(self, monkeypatch, tmp_path):
        presenter = self._make_presenter(monkeypatch, tmp_path, with_soffice=False)
        pptx = tmp_path / "test.pptx"
        pptx.write_bytes(b"fake pptx")

        with patch("os.startfile", side_effect=Exception("fail")):
            result = presenter._open_fallback(str(pptx))
        assert result is False


class TestNavigation:
    """LibreOffice CLI mode: navigation methods are safe no-ops."""

    def test_next_slide_no_op(self):
        presenter = PPTPresenter()
        presenter.next_slide()  # should not raise

    def test_prev_slide_no_op(self):
        presenter = PPTPresenter()
        presenter.prev_slide()

    def test_goto_slide_no_op(self):
        presenter = PPTPresenter()
        presenter.goto_slide(3)

    def test_get_current_slide_returns_1(self):
        presenter = PPTPresenter()
        assert presenter.get_current_slide() == 1
