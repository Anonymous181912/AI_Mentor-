"""T1-1: PDF -> chapters extraction.

Input : path to a PDF file
Output: dict with status, source, total_pages, chapters
        each chapter = {title, start_page, end_page, page_count, text}
        page numbers are 1-based (human counting)

Order of methods:
  1. PDF bookmarks/outline
  2. Chapter/Unit headings in page text
  3. Fallback: 10-page chunks
Scanned PDFs (no readable text) return status="scanned_pdf".
"""

import re

from pypdf import PdfReader
from pypdf.errors import PdfReadError

CHUNK_SIZE = 10
MIN_CHARS_PER_PAGE = 20

HEADING_RE = re.compile(
    r"^\s*(chapter|unit|module)\s+([0-9]+|[ivxlcdm]+)\b[:.\-]?\s*(.*)$",
    re.IGNORECASE,
)


def _result(status, message, source, total_pages, chapters):
    return {
        "status": status,
        "message": message,
        "source": source,
        "total_pages": total_pages,
        "chapters": chapters,
    }


def _make_chapter(title, start_page, end_page, page_texts):
    # page_texts is 0-based list, start/end are 1-based inclusive
    text = "\n".join(page_texts[start_page - 1:end_page]).strip()
    return {
        "title": title,
        "start_page": start_page,
        "end_page": end_page,
        "page_count": end_page - start_page + 1,
        "text": text,
    }


def _bookmark_starts(reader):
    """Return [(title, start_page_1based), ...] from PDF outline, top level only."""
    starts = []
    try:
        outline = reader.outline
    except Exception:
        return starts
    for item in outline:
        if isinstance(item, list):
            continue  # nested sub-bookmarks: skip, chapters are top level
        try:
            page_index = reader.get_destination_page_number(item)
            title = str(item.title).strip()
        except Exception:
            continue
        if title and page_index is not None:
            starts.append((title, page_index + 1))  # 0-based -> 1-based
    starts.sort(key=lambda x: x[1])
    return starts


def _heading_starts(page_texts):
    """Return [(title, start_page_1based), ...] from Chapter/Unit/Module lines."""
    starts = []
    seen_pages = set()
    for index, text in enumerate(page_texts):
        for line in text.splitlines():
            if HEADING_RE.match(line) and (index + 1) not in seen_pages:
                starts.append((line.strip()[:80], index + 1))
                seen_pages.add(index + 1)
                break
    return starts


def _chapters_from_starts(starts, total_pages, page_texts):
    chapters = []
    if starts and starts[0][1] > 1:
        front_text = "\n".join(page_texts[:starts[0][1] - 1]).strip()
        if front_text:
            chapters.append(
                _make_chapter("Front Matter", 1, starts[0][1] - 1, page_texts)
            )
    for i, (title, start) in enumerate(starts):
        end = starts[i + 1][1] - 1 if i + 1 < len(starts) else total_pages
        if end >= start:
            chapters.append(_make_chapter(title, start, end, page_texts))
    return chapters


def _chunk_chapters(total_pages, page_texts):
    chapters = []
    part = 1
    for start in range(1, total_pages + 1, CHUNK_SIZE):
        end = min(start + CHUNK_SIZE - 1, total_pages)
        chapters.append(_make_chapter(f"Part {part}", start, end, page_texts))
        part += 1
    return chapters


def extract_chapters(pdf_path):
    """Extract chapters from a PDF. Returns the dict described above."""
    try:
        reader = PdfReader(pdf_path)
        if reader.is_encrypted:
            reader.decrypt("")
        total_pages = len(reader.pages)
    except (PdfReadError, OSError, ValueError):
        return _result("invalid_pdf", "This file could not be read as a PDF.",
                       None, 0, [])

    if total_pages == 0:
        return _result("empty_pdf", "This PDF has no pages.", None, 0, [])

    page_texts = []
    for page in reader.pages:
        try:
            page_texts.append(page.extract_text() or "")
        except Exception:
            page_texts.append("")

    avg_chars = sum(len(t.strip()) for t in page_texts) / total_pages
    if avg_chars < MIN_CHARS_PER_PAGE:
        return _result(
            "scanned_pdf",
            "This looks like a scanned PDF with no readable text, "
            "so chapters cannot be extracted.",
            None, total_pages, [],
        )

    starts = [(t, p) for t, p in _bookmark_starts(reader) if 1 <= p <= total_pages]
    if starts:
        return _result("ok", "", "bookmarks", total_pages,
                       _chapters_from_starts(starts, total_pages, page_texts))

    starts = _heading_starts(page_texts)
    if starts:
        return _result("ok", "", "headings", total_pages,
                       _chapters_from_starts(starts, total_pages, page_texts))

    return _result("ok", "", "page_chunks", total_pages,
                   _chunk_chapters(total_pages, page_texts))
