"""
Presenter - Open PPT presentation mode.

No Office / COM dependency. Uses LibreOffice (soffice --show) when
available, otherwise opens with the default system application.

Security: subprocess with list args (no shell), error sanitization,
path normalization.
"""
import os
import sys
import subprocess
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import BASE_DIR
from core.utils import _sanitize_error, LIBREOFFICE_CANDIDATES


class PPTPresenter:
    """Open PPT in presentation mode via LibreOffice (no Office needed)."""

    def __init__(self):
        self._soffice = None
        self._lock = threading.Lock()
        self._detect_libreoffice()

    def _detect_libreoffice(self):
        """Probe common install paths and PATH for soffice.exe."""
        for candidate in LIBREOFFICE_CANDIDATES:
            if candidate and os.path.exists(candidate):
                self._soffice = candidate
                return
        which = self._which("soffice")
        if which:
            self._soffice = which

    @staticmethod
    def _which(name):
        """shutil.which wrapper."""
        import shutil
        return shutil.which(name)

    def open_presentation(self, file_path):
        """
        Open a PPT file in presentation mode.

        Uses LibreOffice (soffice --show) when available, otherwise opens
        with the default system application.

        Returns True on success, False on failure.
        """
        file_path = os.path.normpath(os.path.abspath(file_path))
        if not os.path.exists(file_path):
            return False

        if self._soffice:
            try:
                # --show starts presentation mode (slideshow) immediately
                proc = subprocess.Popen(
                    [self._soffice, "--show", file_path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except Exception as e:
                print(f"[Presenter LibreOffice Error] {_sanitize_error(e)}")
                return self._open_fallback(file_path)
        return self._open_fallback(file_path)

    def _open_fallback(self, file_path):
        """Fallback: open PPT with default system application."""
        try:
            if sys.platform == "win32":
                os.startfile(file_path)
            else:
                subprocess.Popen(["open", file_path])
            return True
        except Exception as e:
            print(f"[Presenter Fallback Error] {_sanitize_error(e)}")
            return False

    def next_slide(self):
        """Go to next slide in presentation (no-op without Office COM)."""
        # LibreOffice CLI cannot be remote-controlled for slide changes;
        # navigation happens inside the embedded preview window instead.
        pass

    def prev_slide(self):
        """Go to previous slide (no-op without Office COM)."""
        pass

    def goto_slide(self, slide_num):
        """Jump to a specific slide number (no-op without Office COM)."""
        pass

    def get_current_slide(self):
        """Get current slide number (always 1 — sync via preview instead)."""
        return 1

    def close(self):
        """Close presenter resources (no-op for CLI mode)."""
        pass
