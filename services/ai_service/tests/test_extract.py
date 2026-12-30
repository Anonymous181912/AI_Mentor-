"""T1-1 tests: PDF -> chapters (bookmarks, headings, chunks, scanned, invalid)."""

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.course_builder.extract import extract_chapters

FILLER = "This is readable lesson content for testing chapter extraction."


def _escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path, page_texts, bookmarks=None, title=None, password=None):
    """Build a small real PDF with text pages and optional bookmarks, title and password."""
    writer = PdfWriter()
    if title:
        writer.add_metadata({"/Title": title})
    for text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        if text:
            commands = ["BT", "/F1 12 Tf", "72 720 Td"]
            for i, line in enumerate(text.split("\n")):
                if i:
                    commands.append("0 -16 Td")
                commands.append(f"({_escape(line)}) Tj")
            commands.append("ET")
            stream = DecodedStreamObject()
            stream.set_data("\n".join(commands).encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
            font = DictionaryObject()
            font.update({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            fonts = DictionaryObject()
            fonts[NameObject("/F1")] = writer._add_object(font)
            resources = DictionaryObject()
            resources[NameObject("/Font")] = fonts
            page[NameObject("/Resources")] = resources
    for title, page_index in (bookmarks or []):
        writer.add_outline_item(title=title, page_number=page_index)
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    with open(path, "wb") as f:
        writer.write(f)
    return str(path)


def _ranges(result):
    return [(c["title"], c["start_page"], c["end_page"]) for c in result["chapters"]]


def test_bookmarks_pdf(tmp_path):
    pdf = make_pdf(tmp_path / "b.pdf", [FILLER] * 6,
                   [("Introduction", 0), ("Basics", 2), ("Advanced", 4)])
    result = extract_chapters(pdf)
    assert result["status"] == "ok"
    assert result["source"] == "bookmarks"
    assert [(c["title"], c["start_page"], c["end_page"]) for c in result["chapters"]] == [
        ("Introduction", 1, 2), ("Basics", 3, 4), ("Advanced", 5, 6),
    ]


def test_headings_pdf(tmp_path):
    pdf = make_pdf(tmp_path / "h.pdf", [
        f"Chapter 1 Start\n{FILLER}", FILLER,
        f"Chapter 2 Next\n{FILLER}", FILLER,
    ])
    result = extract_chapters(pdf)
    assert result["source"] == "headings"
    assert [(c["title"], c["start_page"], c["end_page"]) for c in result["chapters"]] == [
        ("Chapter 1 Start", 1, 2), ("Chapter 2 Next", 3, 4),
    ]


def test_plain_pdf_chunks(tmp_path):
    pdf = make_pdf(tmp_path / "c.pdf", [FILLER] * 25)
    result = extract_chapters(pdf)
    assert result["source"] == "page_chunks"
    assert [(c["title"], c["start_page"], c["end_page"]) for c in result["chapters"]] == [
        ("Part 1", 1, 10), ("Part 2", 11, 20), ("Part 3", 21, 25),
    ]


def test_scanned_pdf(tmp_path):
    pdf = make_pdf(tmp_path / "s.pdf", ["", ""])
    result = extract_chapters(pdf)
    assert result["status"] == "scanned_pdf"
    assert result["chapters"] == []


def test_invalid_pdf(tmp_path):
    bad = tmp_path / "x.pdf"
    bad.write_text("not a pdf")
    result = extract_chapters(str(bad))
    assert result["status"] == "invalid_pdf"
    assert result["chapters"] == []


def test_empty_pdf(tmp_path):
    path = tmp_path / "e.pdf"
    with open(path, "wb") as f:
        PdfWriter().write(f)
    result = extract_chapters(str(path))
    assert result["status"] == "empty_pdf"
    assert result["chapters"] == []


def test_empty_page_in_middle(tmp_path):
    # One blank page between text pages: not scanned, chapters still split,
    # and the blank page stays inside the chapter it belongs to.
    pdf = make_pdf(tmp_path / "gap.pdf", [
        f"Chapter 1 Start\n{FILLER}", "",
        f"Chapter 2 Next\n{FILLER}", FILLER,
    ])
    result = extract_chapters(pdf)
    assert result["status"] == "ok"
    assert result["source"] == "headings"
    assert [(c["title"], c["start_page"], c["end_page"]) for c in result["chapters"]] == [
        ("Chapter 1 Start", 1, 2), ("Chapter 2 Next", 3, 4),
    ]


def test_heading_regex_edge_cases(tmp_path):
    # UNIT / roman numerals / Module with colon are headings;
    # normal sentences mentioning "chapter" are not (no false positives).
    pdf = make_pdf(tmp_path / "edge.pdf", [
        f"UNIT 3 Networks\n{FILLER}",
        f"This chapter 5 explains routing in detail.\n{FILLER}",
        f"CHAPTER IV Signals\n{FILLER}",
        f"Chapter and verse are different things.\n{FILLER}",
        f"Module 2: APIs\n{FILLER}",
    ])
    result = extract_chapters(pdf)
    assert result["source"] == "headings"
    assert [(c["title"], c["start_page"], c["end_page"]) for c in result["chapters"]] == [
        ("UNIT 3 Networks", 1, 2),
        ("CHAPTER IV Signals", 3, 4),
        ("Module 2: APIs", 5, 5),
    ]


def test_chapters_that_start_on_the_same_page_are_all_kept(tmp_path):
    pdf = make_pdf(tmp_path / "same.pdf", [FILLER] * 4, [("One", 0), ("Two", 0), ("Three", 2)])
    assert _ranges(extract_chapters(pdf)) == [("One", 1, 1), ("Two", 1, 2), ("Three", 3, 4)]


def test_a_single_book_bookmark_opens_to_its_chapters(tmp_path):
    path = tmp_path / "book.pdf"
    make_pdf(path, [FILLER] * 4)
    writer = PdfWriter(clone_from=str(path))
    book = writer.add_outline_item("The SQL Book", 0)
    writer.add_outline_item("Select", 0, parent=book)
    writer.add_outline_item("Joins", 2, parent=book)
    writer.write(str(path))
    assert _ranges(extract_chapters(str(path))) == [("Select", 1, 2), ("Joins", 3, 4)]


def test_contents_page_and_running_headers_are_not_chapters(tmp_path):
    pdf = make_pdf(tmp_path / "r.pdf", [
        "Contents\nChapter 1 Rows 2\nChapter 2 Joins 4\nChapter 3 Views 5",
        f"Chapter 1 Rows\n{FILLER}", f"Chapter 1 Rows 3\n{FILLER}",
        f"Chapter 2\nJoins\n{FILLER}", f"Chapter 3 Views\n{FILLER}",
    ])
    assert _ranges(extract_chapters(pdf)) == [
        ("Front Matter", 1, 1), ("Chapter 1 Rows", 2, 3), ("Chapter 2 Joins", 4, 4), ("Chapter 3 Views", 5, 5)]


def test_password_protected_pdf_says_so(tmp_path):
    result = extract_chapters(make_pdf(tmp_path / "p.pdf", [FILLER], password="secret"))
    assert result["status"] == "encrypted_pdf"
    assert "password" in result["message"]


def test_title_comes_from_the_pdf(tmp_path):
    assert extract_chapters(make_pdf(tmp_path / "t.pdf", [FILLER], title=" SQL Notes "))["title"] == "SQL Notes"
    assert extract_chapters(make_pdf(tmp_path / "n.pdf", [FILLER]))["title"] == ""
