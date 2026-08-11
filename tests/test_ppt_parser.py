"""
Tests for core/ppt_parser.py — PPTX parsing logic.
"""
import os
import pytest

from core.ppt_parser import (
    parse_pptx,
    get_slide_count,
    get_ppt_summary,
    _extract_table_text,
    _extract_chart_text,
)


class TestParsePptx:

    def test_parses_three_slides(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert len(slides) == 3

    def test_slide_index_is_1_based(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert slides[0]["index"] == 1
        assert slides[1]["index"] == 2
        assert slides[2]["index"] == 3

    def test_extracts_titles(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert slides[0]["title"] == "第一页"
        assert slides[1]["title"] == "第二页"
        assert slides[2]["title"] == "第三页"

    def test_extracts_content_lists(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        # Each slide has body lines in content; body lines may be merged
        # into one text-frame string, so check substring membership
        all_content_0 = " ".join(slides[0]["content"])
        all_content_1 = " ".join(slides[1]["content"])
        assert "这是内容A" in all_content_0
        assert "数据1" in all_content_1

    def test_extracts_notes(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert "备注1" in slides[0]["notes"]
        assert "备注2" in slides[1]["notes"]

    def test_slide_without_notes_has_empty_notes(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert slides[2]["notes"] == ""

    def test_raw_text_contains_title_marker(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert "[标题]" in slides[0]["raw_text"]

    def test_raw_text_contains_body_marker(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert "[正文]" in slides[0]["raw_text"]

    def test_raw_text_contains_notes_marker(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        assert "[备注]" in slides[0]["raw_text"]

    def test_shape_count_positive(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        for s in slides:
            assert s["shape_count"] > 0

    def test_has_table_false_without_table(self, sample_pptx):
        slides = parse_pptx(sample_pptx)
        for s in slides:
            assert s["has_table"] is False

    def test_has_table_true_when_table_present(self, slide_with_table):
        slides = parse_pptx(slide_with_table)
        assert slides[0]["has_table"] is True

    def test_table_content_extracted(self, slide_with_table):
        slides = parse_pptx(slide_with_table)
        # The table text should appear somewhere in content
        all_content = " ".join(slides[0]["content"])
        assert "Q1" in all_content
        assert "300" in all_content

    def test_empty_pptx_returns_empty_list(self, empty_pptx):
        slides = parse_pptx(empty_pptx)
        assert slides == []

    def test_nonexistent_file_raises(self):
        with pytest.raises(Exception):
            parse_pptx("nonexistent_file.pptx")


class TestGetSlideCount:

    def test_correct_count(self, sample_pptx):
        assert get_slide_count(sample_pptx) == 3

    def test_empty_deck_zero(self, empty_pptx):
        assert get_slide_count(empty_pptx) == 0


class TestGetPptSummary:

    def test_summary_has_required_keys(self, sample_pptx):
        summary = get_ppt_summary(sample_pptx)
        assert "file_path" in summary
        assert "total_slides" in summary
        assert "titles" in summary
        assert "slides" in summary

    def test_summary_total_matches(self, sample_pptx):
        summary = get_ppt_summary(sample_pptx)
        assert summary["total_slides"] == 3
        assert len(summary["titles"]) == 3

    def test_summary_titles_use_fallback_for_empty(self, empty_pptx):
        summary = get_ppt_summary(empty_pptx)
        assert summary["total_slides"] == 0
        assert summary["titles"] == []

    def test_summary_file_path_is_basename_only(self, sample_pptx):
        """Security: file_path should only return basename, not full path."""
        summary = get_ppt_summary(sample_pptx)
        assert summary["file_path"] == os.path.basename(sample_pptx)
        assert "\\" not in summary["file_path"]


class TestExtractTableText:

    def test_simple_table(self):
        class FakeTable:
            def __init__(self, rows):
                self.rows = [
                    type("FakeRow", (), {"cells": [
                        type("FakeCell", (), {"text": val})() for val in row
                    ]})()
                    for row in rows
                ]

        tbl = FakeTable([["A", "B"], ["1", "2"]])
        result = _extract_table_text(tbl)
        assert "A" in result
        assert "B" in result
        assert "1" in result
        assert "2" in result

    def test_empty_table_returns_empty_string(self):
        class FakeTable:
            rows = []

        result = _extract_table_text(FakeTable())
        assert result == ""


class TestExtractChartText:

    def test_with_chart_type(self):
        class FakeChart:
            chart_type = "bar_chart"

        result = _extract_chart_text(FakeChart())
        assert "bar_chart" in result

    def test_without_chart_type_returns_generic(self):
        class FakeChart:
            @property
            def chart_type(self):
                raise Exception("no chart")

        result = _extract_chart_text(FakeChart())
        assert result == "[图表]"
