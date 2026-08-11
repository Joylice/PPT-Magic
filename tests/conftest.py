"""
Shared fixtures for the PPT Digital Human test suite.
"""
import os
import sys
import json
import tempfile
import shutil

import pytest
import fitz  # PyMuPDF
from pptx import Presentation as PptxPresentation
from pptx.util import Inches, Pt

# Ensure project root is on path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


# ── Config isolation ──────────────────────────────────────────────

@pytest.fixture
def isolated_config_dir(tmp_path, monkeypatch):
    """Redirect config.py's data directory to a temp path so tests
    never clobber the real user config."""
    import config as cfg_mod

    fake_data_dir = tmp_path / "data"
    fake_data_dir.mkdir(exist_ok=True)
    fake_db_file = fake_data_dir / "app.db"
    fake_legacy_file = fake_data_dir / "config.json"

    monkeypatch.setattr(cfg_mod, "DATA_DIR", str(fake_data_dir))
    monkeypatch.setattr(cfg_mod, "DB_FILE", str(fake_db_file))
    monkeypatch.setattr(cfg_mod, "LEGACY_CONFIG_FILE", str(fake_legacy_file))

    # Reset cached DB connection so tests use the isolated database
    cfg_mod._db_conn = None

    return fake_data_dir


@pytest.fixture
def clean_config(isolated_config_dir):
    """Ensure config starts from defaults in the isolated dir."""
    import config as cfg_mod
    # Force a fresh save
    cfg_mod.save_config(cfg_mod.DEFAULT_CONFIG.copy())
    return cfg_mod


# ── Test PPTX file factory ─────────────────────────────────────────

@pytest.fixture
def make_test_pptx(tmp_path):
    """Factory that creates a real .pptx file with configurable slides."""
    def _make(slide_specs=None, filename="test_deck.pptx"):
        """
        slide_specs: list of dicts, each dict describes one slide:
            {
                "title": str,
                "body": list[str] lines,
                "notes": str (optional),
                "table": list[list[str]] rows (optional),
            }
        Returns path to the .pptx file.
        """
        prs = PptxPresentation()
        if slide_specs is None:
            slide_specs = [
                {"title": "第一页", "body": ["这是内容A", "这是内容B"], "notes": "这是备注1"},
                {"title": "第二页", "body": ["数据1", "数据2"], "notes": "备注2"},
                {"title": "第三页", "body": ["结论", "总结"]},
            ]

        for spec in slide_specs:
            # Use layout 5 (Title Only) so the title placeholder is present
            title_layout = prs.slide_layouts[5]
            slide = prs.slides.add_slide(title_layout)

            # Title — set through the placeholder so ppt_parser detects it
            title = spec.get("title", "")
            if title and slide.shapes.title:
                slide.shapes.title.text = title

            # Body lines
            body = spec.get("body", [])
            if body:
                bx = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(4))
                btf = bx.text_frame
                for i, line in enumerate(body):
                    p = btf.paragraphs[0] if i == 0 else btf.add_paragraph()
                    p.text = line

            # Table
            table_data = spec.get("table")
            if table_data:
                rows = len(table_data)
                cols = len(table_data[0]) if table_data else 1
                tbl_shape = slide.shapes.add_table(rows, cols, Inches(1), Inches(5), Inches(6), Inches(2))
                for r, row in enumerate(table_data):
                    for c, val in enumerate(row):
                        tbl_shape.table.cell(r, c).text = val

            # Notes
            notes = spec.get("notes", "")
            if notes:
                notes_slide = slide.notes_slide
                notes_slide.notes_text_frame.text = notes

        path = tmp_path / filename
        prs.save(str(path))
        return str(path)

    return _make


@pytest.fixture
def sample_pptx(make_test_pptx):
    """A standard 3-slide test PPTX."""
    return make_test_pptx()


@pytest.fixture
def empty_pptx(tmp_path):
    """A PPTX file with zero slides."""
    prs = PptxPresentation()
    path = tmp_path / "empty.pptx"
    prs.save(str(path))
    return str(path)


@pytest.fixture
def slide_with_table(make_test_pptx):
    """A PPTX with a table on one slide."""
    return make_test_pptx(
        slide_specs=[
            {
                "title": "数据页",
                "body": ["销售额"],
                "table": [["Q1", "Q2", "Q3"], ["100", "200", "300"]],
                "notes": "季度数据",
            }
        ],
        filename="table_deck.pptx",
    )


# ── Test PDF file factory ──────────────────────────────────────────

@pytest.fixture
def make_test_pdf(tmp_path):
    """Factory that creates a real .pdf file with configurable pages."""
    def _make(page_specs=None, filename="test_doc.pdf"):
        """
        page_specs: list of dicts, each dict describes one page:
            {
                "title": str,
                "body": list[str] lines,
            }
        Returns path to the .pdf file.
        """
        if page_specs is None:
            page_specs = [
                {"title": "Page One", "body": ["Content A", "Content B"]},
                {"title": "Page Two", "body": ["Data 1", "Data 2"]},
                {"title": "Page Three", "body": ["Conclusion", "Summary"]},
            ]

        doc = fitz.open()
        for spec in page_specs:
            page = doc.new_page()
            y = 72  # top margin in points

            # Title
            title = spec.get("title", "")
            if title:
                page.insert_text(
                    fitz.Point(72, y),
                    title,
                    fontname="helv",
                    fontsize=16,
                )
                y += 24

            # Body lines
            for line in spec.get("body", []):
                page.insert_text(
                    fitz.Point(72, y),
                    line,
                    fontname="helv",
                    fontsize=11,
                )
                y += 16

        path = tmp_path / filename
        doc.save(str(path))
        doc.close()
        return str(path)

    return _make


@pytest.fixture
def sample_pdf(make_test_pdf):
    """A standard 3-page test PDF."""
    return make_test_pdf()


@pytest.fixture
def single_page_pdf(make_test_pdf):
    """A single-page PDF with minimal content."""
    return make_test_pdf(
        page_specs=[{"title": "Only Page", "body": ["Hello"]}],
        filename="single.pdf",
    )
