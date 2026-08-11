"""
PPT Preview - Export PPTX slides to PNG images for in-app preview.

Single engine: LibreOffice (soffice headless -> PDF -> PyMuPDF render).
No Office / COM dependency.

If LibreOffice is not installed, is_available() returns False and callers
fall back to the text-summary view.

Security: file validation via _validate_pptx_file, subprocess with list
args (no shell), 120s timeout, temp output dir cleaned via atexit,
decompression-bomb guard on rendered images.
"""
import os
import sys
import shutil
import subprocess
import threading
import atexit
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import BASE_DIR
from core.ppt_parser import _validate_pptx_file
from core.pdf_parser import _validate_pdf_file
from core.utils import _sanitize_error, LIBREOFFICE_CANDIDATES


class PPTPreview:
    """
    Export PPTX slides to PNG images for embedded preview via LibreOffice.

    Usage:
        preview = PPTPreview()
        if preview.is_available():
            paths = preview.export_all(pptx_path)      # background-safe
            img = preview.get_slide_image(1)           # cached PIL image
        preview.cleanup()
    """

    def __init__(self, out_dir=None):
        self.engine = None          # "libreoffice" | None
        self._soffice = None
        self._lock = threading.Lock()
        self._out_dir = out_dir or tempfile.mkdtemp(prefix="pptdh_preview_")
        self._cache = {}          # {slide_index_1based: PIL Image}
        self._paths = {}          # {slide_index_1based: png_path}
        self._soffice = self._detect_libreoffice()
        if self._soffice:
            self.engine = "libreoffice"
        atexit.register(self.cleanup)

    @staticmethod
    def _detect_libreoffice():
        """Probe common install paths and PATH for soffice.exe."""
        for candidate in LIBREOFFICE_CANDIDATES:
            if candidate and os.path.exists(candidate):
                return candidate
        which = shutil.which("soffice")
        if which:
            return which
        return None

    def is_available(self):
        """Whether LibreOffice export engine is available."""
        return self.engine == "libreoffice" and self._soffice is not None

    def export_all(self, pptx_path):
        """
        Export all slides of a PPTX to PNG files in the output dir.

        Returns dict {1based_index: png_path} on success.
        Raises ValueError/OSError when export fails (caller falls back).
        """
        pptx_path = _validate_pptx_file(pptx_path)
        if not self.is_available():
            raise OSError("未检测到 LibreOffice，请安装后重试（https://www.libreoffice.org）")
        return self._export_via_libreoffice(pptx_path)

    def export_pdf(self, pdf_path):
        """
        Export all pages of a PDF to PNG files using PyMuPDF directly.
        No LibreOffice needed.

        Returns dict {1based_index: png_path} on success.
        """
        pdf_path = _validate_pdf_file(pdf_path)
        try:
            import fitz  # PyMuPDF
        except ImportError:
            raise OSError("PyMuPDF 未安装，无法渲染 PDF 预览")

        try:
            doc = fitz.open(pdf_path)
            self._paths = {}
            for i, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
                png_path = os.path.join(self._out_dir, f"slide_{i:03d}.png")
                pix.save(png_path)
                if os.path.exists(png_path):
                    self._paths[i] = png_path
            doc.close()
            return dict(self._paths)
        except Exception as e:
            print(f"[PPTPreview PDF Render Error] {_sanitize_error(e)}")
            raise OSError("PDF 预览渲染失败，已回退文字模式") from e

    # ============================================
    # Engine: LibreOffice headless
    # ============================================

    def _export_via_libreoffice(self, pptx_path):
        """
        Convert PPTX to PDF via soffice headless, then render pages to PNG
        with PyMuPDF.
        """
        if not self._soffice:
            raise OSError("LibreOffice 不可用")

        # LibreOffice outputs PDF with same basename as input
        pdf_name = os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf"
        pdf_path = os.path.join(self._out_dir, pdf_name)
        try:
            proc = subprocess.run(
                [self._soffice, "--headless", "--convert-to", "pdf",
                 "--outdir", self._out_dir, pptx_path],
                capture_output=True, timeout=120,
            )
        except subprocess.TimeoutExpired:
            print("[PPTPreview LibreOffice] conversion timed out")
            raise OSError("PPT 预览转换超时，已回退文字模式")
        except Exception as e:
            print(f"[PPTPreview LibreOffice] {_sanitize_error(e)}")
            raise OSError("PPT 预览转换失败，已回退文字模式") from e

        if proc.returncode != 0:
            stderr = ""
            raw_stderr = getattr(proc, "stderr", None)
            if raw_stderr is not None:
                try:
                    stderr = raw_stderr.decode("utf-8", errors="replace")
                except Exception:
                    stderr = str(raw_stderr)
            print(f"[PPTPreview LibreOffice] rc={proc.returncode} stderr={stderr[:300]}")
            raise OSError("PPT 预览转换失败，已回退文字模式")
        if not os.path.exists(pdf_path):
            # Fallback: search for any PDF in out_dir
            found = [f for f in os.listdir(self._out_dir) if f.lower().endswith(".pdf")]
            if found:
                pdf_path = os.path.join(self._out_dir, found[0])
            else:
                print(f"[PPTPreview LibreOffice] no PDF in {self._out_dir}")
                raise OSError("PPT 预览转换失败，已回退文字模式")

        try:
            import fitz  # PyMuPDF
        except ImportError:
            raise OSError("PyMuPDF 未安装，无法渲染 PPT 预览")

        try:
            doc = fitz.open(pdf_path)
            self._paths = {}
            for i, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
                png_path = os.path.join(self._out_dir, f"slide_{i:03d}.png")
                pix.save(png_path)
                if os.path.exists(png_path):
                    self._paths[i] = png_path
            doc.close()
            return dict(self._paths)
        except Exception as e:
            print(f"[PPTPreview Render Error] {_sanitize_error(e)}")
            raise OSError("PPT 预览渲染失败，已回退文字模式") from e

    def export_slide(self, pptx_path, slide_index_1based):
        """
        Export a single slide to PNG. Returns path or None on failure.
        """
        try:
            paths = self.export_all(pptx_path)
            return paths.get(slide_index_1based)
        except Exception:
            return None

    def get_slide_image(self, slide_index_1based, width=1280, height=720):
        """
        Return a cached PIL Image for the given slide (1-based).
        Returns None when no exported PNG exists.
        """
        from PIL import Image
        if slide_index_1based in self._cache:
            return self._cache[slide_index_1based]

        png_path = self._paths.get(slide_index_1based)
        if not png_path or not os.path.exists(png_path):
            return None

        try:
            # Decompression-bomb protection: reject oversized images
            with Image.open(png_path) as probe:
                probe.verify()
            img = Image.open(png_path)
            if img.width * img.height > 32_000_000:
                return None
            # Downscale to requested preview size (preserve aspect)
            img = self._fit_image(img, width, height)
            self._cache[slide_index_1based] = img
            return img
        except Exception:
            return None

    def get_slide_photoimage(self, slide_index_1based, width=1280, height=720, master=None):
        """
        Return an ImageTk.PhotoImage for embedding in a Tk label.
        master: a Tk widget to keep the image alive (optional).
        """
        from PIL import ImageTk
        img = self.get_slide_image(slide_index_1based, width, height)
        if img is None:
            return None
        photo = ImageTk.PhotoImage(img)
        if master is not None:
            self._cache[f"photo_{slide_index_1based}"] = photo
        return photo

    @staticmethod
    def _fit_image(img, max_w, max_h):
        """Scale image to fit within max_w x max_h preserving aspect ratio.
        Upscales if the image is smaller than the target size."""
        from PIL import Image
        w, h = img.size
        ratio = min(max_w / w, max_h / h)
        new_w = max(1, int(w * ratio))
        new_h = max(1, int(h * ratio))
        if new_w == w and new_h == h:
            return img
        return img.resize((new_w, new_h), Image.LANCZOS)

    def cleanup(self):
        """Remove the temp output directory."""
        self._cache.clear()
        self._paths.clear()
        if self._out_dir and os.path.isdir(self._out_dir):
            import shutil as _shutil
            _shutil.rmtree(self._out_dir, ignore_errors=True)
