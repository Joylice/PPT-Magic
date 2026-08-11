"""
Tests for core/pdf_parser.py — PDF parsing logic.
"""
import os
import pytest

from core.pdf_parser import (
    parse_pdf,
    get_pdf_page_count,
    get_pdf_summary,
    _validate_pdf_file,
)


class TestValidatePdfFile:

    def test_valid_pdf(self, sample_pdf):
        result = _validate_pdf_file(sample_pdf)
        assert result == os.path.normpath(sample_pdf)

    def test_nonexistent_file_raises(self):
        with pytest.raises(FileNotFoundError):
            _validate_pdf_file("nonexistent_file.pdf")

    def test_wrong_extension_raises(self, tmp_path):
        fake = tmp_path / "doc.txt"
        fake.write_text("hello")
        with pytest.raises(ValueError, match="不支持的文件类型"):
            _validate_pdf_file(str(fake))

    def test_empty_file_raises(self, tmp_path):
        empty = tmp_path / "empty.pdf"
        empty.write_text("")
        with pytest.raises(ValueError, match="文件为空"):
            _validate_pdf_file(str(empty))

    def test_none_path_raises(self):
        with pytest.raises(ValueError, match="文件路径无效"):
            _validate_pdf_file(None)


class TestParsePdf:

    def test_returns_list(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        assert isinstance(pages, list)

    def test_correct_page_count(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        assert len(pages) == 3

    def test_page_structure_keys(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        required_keys = {
            "index", "title", "content", "notes",
            "raw_text", "shape_count", "has_chart",
            "has_table", "image_count",
        }
        for p in pages:
            assert required_keys.issubset(p.keys())

    def test_page_index_is_1_based(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        assert pages[0]["index"] == 1
        assert pages[1]["index"] == 2
        assert pages[2]["index"] == 3

    def test_title_extracted(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        assert pages[0]["title"] == "Page One"
        assert pages[1]["title"] == "Page Two"

    def test_content_lines_extracted(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        # Content should contain the body lines
        assert "Content A" in pages[0]["content"]
        assert "Data 1" in pages[1]["content"]

    def test_raw_text_has_markers(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        assert "[标题]" in pages[0]["raw_text"]
        assert "[正文]" in pages[0]["raw_text"]

    def test_notes_always_empty(self, sample_pdf):
        pages = parse_pdf(sample_pdf)
        for p in pages:
            assert p["notes"] == ""

    def test_single_page_pdf(self, single_page_pdf):
        pages = parse_pdf(single_page_pdf)
        assert len(pages) == 1
        assert pages[0]["title"] == "Only Page"
        assert "Hello" in pages[0]["content"]


class TestGetPdfPageCount:

    def test_correct_count(self, sample_pdf):
        assert get_pdf_page_count(sample_pdf) == 3

    def test_single_page(self, single_page_pdf):
        assert get_pdf_page_count(single_page_pdf) == 1


class TestGetPdfSummary:

    def test_summary_has_required_keys(self, sample_pdf):
        summary = get_pdf_summary(sample_pdf)
        assert "file_path" in summary
        assert "total_pages" in summary
        assert "titles" in summary
        assert "pages" in summary

    def test_summary_total_matches(self, sample_pdf):
        summary = get_pdf_summary(sample_pdf)
        assert summary["total_pages"] == 3
        assert len(summary["titles"]) == 3

    def test_summary_file_path_is_basename(self, sample_pdf):
        summary = get_pdf_summary(sample_pdf)
        assert summary["file_path"] == os.path.basename(sample_pdf)
        assert "\\" not in summary["file_path"]
