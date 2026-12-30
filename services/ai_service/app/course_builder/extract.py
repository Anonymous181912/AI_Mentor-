"""T1-1: PDF -> chapters extraction.

Input : path to a PDF file
Output: dict with status, message, title, source, total_pages, chapters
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

CHUNK_SIZE = 10
MIN_CHARS_PER_PAGE = 20

HEADING_RE = re.compile(
    r"^\s*(chapter|unit|module)\s+([0-9]+|[ivxlcdm]+)\b[:.\-]?\s*(.*)$",
    re.IGNORECASE,
)


def _result(status, message, source, total_pages, chapters, title=""):
    return {
        "status": status,
        "message": message,
        "title": title,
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
    """Return [(title, start_page_1based), ...] from the PDF outline, top level only."""
    starts = []
    try:
        outline = reader.outline
    except Exception:
        return starts
    # Many books have one bookmark (the book) with the chapters inside it: open that one.
    if len(outline) == 2 and isinstance(outline[1], list):
        outline = outline[1]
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
    last_number = None
    for page, text in enumerate(page_texts, start=1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        found = [(i, match) for i, line in enumerate(lines) if (match := HEADING_RE.match(line))]
        if not found or len(found) >= 3:  # three or more on one page is a table of contents
            continue
        index, match = found[0]
        number = (match[1].lower(), match[2].lower())
        if number == last_number:  # the same heading repeated at the top of every page
            continue
        last_number = number
        title = lines[index]
        if not match[3] and index + 1 < len(lines):  # "Chapter 2" with its name on the next line
            title = f"{title} {lines[index + 1]}"
        starts.append((title[:80], page))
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
        # Two chapters can start on the same page: both keep that page.
        chapters.append(_make_chapter(title, start, max(start, end), page_texts))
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
        if reader.is_encrypted and not reader.decrypt(""):
            return _result("encrypted_pdf", "This PDF is locked with a password. Save an unlocked copy first.",
                           None, 0, [])
        total_pages = len(reader.pages)
        title = str((reader.metadata or {}).get("/Title") or "").strip()
    except Exception:  # a damaged file can fail anywhere inside pypdf, with any error type
        return _result("invalid_pdf", "This file could not be read as a PDF.",
                       None, 0, [])

    if total_pages == 0:
        return _result("empty_pdf", "This PDF has no pages.", None, 0, [])

    page_texts = []
    for index in range(total_pages):
        try:
            page_texts.append(reader.pages[index].extract_text() or "")
        except Exception:
            page_texts.append("")

    avg_chars = sum(len(t.strip()) for t in page_texts) / total_pages
    if avg_chars < MIN_CHARS_PER_PAGE:
        return _result(
            "scanned_pdf",
            "This looks like a scanned PDF with no readable text, "
            "so chapters cannot be extracted. Type or paste its text by hand.",
            None, total_pages, [], title,
        )

    for source, starts in (
        ("bookmarks", [(t, p) for t, p in _bookmark_starts(reader) if 1 <= p <= total_pages]),
        ("headings", _heading_starts(page_texts)),
    ):
        if starts:
            return _result("ok", "", source, total_pages,
                           _chapters_from_starts(starts, total_pages, page_texts), title)

    return _result("ok", "", "page_chunks", total_pages,
                   _chunk_chapters(total_pages, page_texts), title)
