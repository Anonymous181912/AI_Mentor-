"""T1-5 tests: chapter title -> existing topic matching."""

from app.course_builder.topic_match import match_topics

BANK = ["Python Basic", "Data Structures", "SQL Fundamentals"]


def chapter(title):
    return {"title": title, "start_page": 1, "end_page": 5,
            "page_count": 5, "text": "..."}


def test_exact_match_reuses_topic():
    [result] = match_topics([chapter("Data Structures")], BANK)
    assert result["matched_topic"] == "Data Structures"
    assert result["similarity"] == 1.0
    assert result["is_new_topic"] is False


def test_near_match_reuses_topic():
    [result] = match_topics([chapter("Python Basics")], BANK)
    assert result["matched_topic"] == "Python Basic"
    assert result["similarity"] >= 0.85
    assert result["is_new_topic"] is False


def test_case_and_punctuation_ignored():
    [result] = match_topics([chapter("python basics!")], BANK)
    assert result["matched_topic"] == "Python Basic"
    assert result["is_new_topic"] is False


def test_unrelated_title_is_new_topic():
    [result] = match_topics([chapter("Cooking Recipes")], BANK)
    assert result["matched_topic"] is None
    assert result["is_new_topic"] is True


def test_empty_topic_bank_everything_new():
    results = match_topics([chapter("Python Basics"), chapter("SQL")], [])
    assert all(r["is_new_topic"] for r in results)
    assert all(r["matched_topic"] is None for r in results)


def test_original_chapter_fields_preserved():
    [result] = match_topics([chapter("Python Basics")], BANK)
    assert result["start_page"] == 1
    assert result["end_page"] == 5
    assert result["text"] == "..."