"""
PDF Parser - Extract text content from PDF files.
Uses PyMuPDF (fitz) for PDF parsing.

Security: File type validation, size limit.
"""
import os
import sys

import fitz  # PyMuPDF

# Max PDF file size: 100 MB
MAX_PDF_SIZE = 100 * 1024 * 1024

# Max pages to parse (DoS protection)
MAX_PAGES = 500


def _validate_pdf_file(file_path):
    """
    Validate PDF file before parsing.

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
        raise FileNotFoundError(f"文件不存在：{file_path}")

    # Check extension
    ext = os.path.splitext(file_path)[1].lower()
    if ext != ".pdf":
        raise ValueError(f"不支持的文件类型：{ext}，仅支持 .pdf 文件")

    # Check file size
    file_size = os.path.getsize(file_path)
    if file_size > MAX_PDF_SIZE:
        raise ValueError(
            f"文件过大：{file_size / (1024*1024):.1f}MB，"
            f"最大支持 {MAX_PDF_SIZE / (1024*1024):.0f}MB"
        )

    if file_size == 0:
        raise ValueError("文件为空")

    return file_path


def parse_pdf(file_path):
    """
    Parse a PDF file and return a list of page dicts.

    Each page dict contains:
        - index: page number (1-based)
        - title: page title (first line or "第 X 页")
        - content: list of text strings from the page
        - notes: empty string (PDF has no speaker notes)
        - raw_text: full concatenated text for LLM input
    """
    file_path = _validate_pdf_file(file_path)
    doc = fitz.open(file_path)
    pages = []

    try:
        for i, page in enumerate(doc):
            if i >= MAX_PAGES:
                print(f"[PDF Parser] 超过最大页数 {MAX_PAGES}，截断")
                break

            # Extract text
            text = page.get_text().strip()
            lines = [line.strip() for line in text.split("\n") if line.strip()]

            page_data = {
                "index": i + 1,
                "title": "",
                "content": [],
                "notes": "",
                "raw_text": "",
                "shape_count": 0,
                "has_chart": False,
                "has_table": False,
                "image_count": page.get_images(full=True).__length_hint__() if hasattr(page.get_images(full=True), '__length_hint__') else len(page.get_images(full=True)),
            }

            # Extract title (first non-empty line, limited length)
            if lines:
                title = lines[0]
                if len(title) > 50:
                    title = title[:50] + "..."
                page_data["title"] = title

            # Add all lines as content
            if lines:
                page_data["content"] = lines

            # Build raw text for LLM
            parts = []
            if page_data["title"]:
                parts.append(f"[标题] {page_data['title']}")
            if page_data["content"]:
                parts.append("[正文]")
                for item in page_data["content"]:
                    parts.append(f"  - {item}")
            if page_data["image_count"] > 0:
                parts.append(f"[包含 {page_data['image_count']} 张图片]")

            page_data["raw_text"] = "\n".join(parts)
            pages.append(page_data)
    finally:
        doc.close()

    return pages


def get_pdf_page_count(file_path):
    """Return the number of pages in a PDF file."""
    file_path = _validate_pdf_file(file_path)
    doc = fitz.open(file_path)
    try:
        return len(doc)
    finally:
        doc.close()


def get_pdf_summary(file_path):
    """Return a summary dict of the PDF file."""
    pages = parse_pdf(file_path)
    return {
        "file_path": os.path.basename(file_path),
        "total_pages": len(pages),
        "titles": [p["title"] or f"第{p['index']}页" for p in pages],
        "pages": pages,
    }
