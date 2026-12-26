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

CHUNK_SIZE = 10
MIN_CHARS_PER_PAGE = 20


def extract_chapters(pdf_path):
    """Extract chapters from a PDF. Returns the dict described above."""
    raise NotImplementedError("T1-1 implementation in progress")