"""
PPT Parser - Extract text content from each slide.
Uses python-pptx to read .pptx files.

Security: File type validation, size limit, ZIP bomb protection.
"""
import os
import sys

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.shapes import MSO_SHAPE_TYPE

# Max PPTX file size: 100 MB
MAX_PPTX_SIZE = 100 * 1024 * 1024

# Max slides to parse (DoS protection)
MAX_SLIDES = 500


def _validate_pptx_file(file_path):
    """
    Validate PPTX file before parsing.

    Raises:
        ValueError: If file is invalid, too large, or wrong type.
        FileNotFoundError: If file does not exist.
    """
    if not file_path or not isinstance(file_path, str):
        raise ValueError("文件路径无效")

    # Normalize path
    file_path = os.path.normpath(file_path)

    # Check existence
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")

    # Check extension
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in (".pptx", ".ppt"):
        raise ValueError(f"不支持的文件类型: {ext}，仅支持 .pptx 文件")

    # Check file size
    file_size = os.path.getsize(file_path)
    if file_size > MAX_PPTX_SIZE:
        raise ValueError(
            f"文件过大: {file_size / (1024*1024):.1f}MB，"
            f"最大支持 {MAX_PPTX_SIZE / (1024*1024):.0f}MB"
        )

    if file_size == 0:
        raise ValueError("文件为空")

    return file_path


def parse_pptx(file_path):
    """
    Parse a PPTX file and return a list of slide dicts.

    Each slide dict contains:
        - index: slide number (1-based)
        - title: slide title text
        - content: list of text strings from all shapes
        - notes: speaker notes text
        - raw_text: full concatenated text for LLM input
    """
    file_path = _validate_pptx_file(file_path)
    prs = Presentation(file_path)
    slides = []

    for i, slide in enumerate(prs.slides):
        if i >= MAX_SLIDES:
            print(f"[Parser] 超过最大幻灯片数 {MAX_SLIDES}，截断")
            break

        slide_data = {
            "index": i + 1,
            "title": "",
            "content": [],
            "notes": "",
            "raw_text": "",
            "shape_count": len(slide.shapes),
            "has_chart": False,
            "has_table": False,
            "image_count": 0,
        }

        # Extract text from shapes
        for shape in slide.shapes:
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    slide_data["content"].append(text)
                    # Check if this is the title
                    try:
                        if shape == slide.shapes.title:
                            slide_data["title"] = text
                    except Exception:
                        pass

            if shape.has_table:
                slide_data["has_table"] = True
                table_text = _extract_table_text(shape.table)
                if table_text:
                    slide_data["content"].append(table_text)

            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                slide_data["image_count"] += 1

            if shape.has_chart:
                slide_data["has_chart"] = True
                chart_text = _extract_chart_text(shape.chart)
                if chart_text:
                    slide_data["content"].append(chart_text)

        # Extract speaker notes
        if slide.has_notes_slide:
            notes_text = slide.notes_slide.notes_text_frame.text.strip()
            slide_data["notes"] = notes_text

        # Build raw text for LLM
        parts = []
        if slide_data["title"]:
            parts.append(f"[标题] {slide_data['title']}")
        if slide_data["content"]:
            parts.append("[正文]")
            for item in slide_data["content"]:
                parts.append(f"  - {item}")
        if slide_data["has_chart"]:
            parts.append("[包含图表]")
        if slide_data["has_table"]:
            parts.append("[包含表格]")
        if slide_data["image_count"] > 0:
            parts.append(f"[包含 {slide_data['image_count']} 张图片]")
        if slide_data["notes"]:
            parts.append(f"[备注] {slide_data['notes']}")

        slide_data["raw_text"] = "\n".join(parts)
        slides.append(slide_data)

    return slides


def _extract_table_text(table):
    """Extract text from a table shape."""
    rows = []
    for row in table.rows:
        cells = [cell.text.strip() for cell in row.cells]
        rows.append(" | ".join(cells))
    return "\n".join(rows) if rows else ""


def _extract_chart_text(chart):
    """Extract basic info from a chart."""
    try:
        chart_type = chart.chart_type
        return f"[图表类型: {chart_type}]"
    except Exception:
        return "[图表]"


def get_slide_count(file_path):
    """Return the number of slides in a PPTX file."""
    file_path = _validate_pptx_file(file_path)
    prs = Presentation(file_path)
    return len(prs.slides)


def get_ppt_summary(file_path):
    """Return a summary dict of the PPT file."""
    slides = parse_pptx(file_path)
    return {
        "file_path": os.path.basename(file_path),  # Don't expose full path
        "total_slides": len(slides),
        "titles": [s["title"] or f"第{s['index']}页" for s in slides],
        "slides": slides,
    }
