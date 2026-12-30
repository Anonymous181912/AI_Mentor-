"""The Course Builder end to end on real PDF files: read, match, draft, check, write."""
import json

import pytest

from app.course_builder import pipeline
from app.course_builder.__main__ import main as cli_main
from app.course_builder.pipeline import CoursePipelineError, run_course_pipeline
from app.generation import GenerationError
from app.schemas import GenerationResult
from tests.test_extract import FILLER, make_pdf

CHAPTERS = [("Chapter 1 SELECT basics", 0), ("Chapter 2 Joining tables", 2), ("Chapter 3 Grouping data", 4)]
QUESTIONS = [
    {"prompt": f"What is this? {i}", "options": ["Readable lesson content", "b", "c", "d"], "correct_index": 0}
    for i in range(5)
]


class FakeAI:
    """Stands in for the orchestrator. `fail_at` makes that call (1-based) fail."""

    def __init__(self, fail_at=0, rejected=False):
        self.tasks, self.fail_at, self.rejected = [], fail_at, rejected

    def __call__(self, request, providers=None):
        self.tasks.append(request.task)
        if len(self.tasks) == self.fail_at:
            raise GenerationError("Try again in a moment", ["groq: down"], rejected=self.rejected)
        data = {"skill_key": "sql", "level": 2} if request.task == "topic_match" else {
            "summary": "Readable lesson content.", "questions": QUESTIONS}
        return GenerationResult(success=True, data=data, prompt_version="v2", provider="groq")


@pytest.fixture
def dirs(tmp_path):
    return {"courses_dir": tmp_path / "courses", "runs_dir": tmp_path / "runs"}


@pytest.fixture
def sql_pdf(tmp_path):
    return make_pdf(tmp_path / "intro-sql.pdf", [FILLER] * 6, CHAPTERS, title="Introduction to SQL")


def _approve(dirs, slug, **changes):
    path = dirs["courses_dir"] / f"{slug}.json"
    course = json.loads(path.read_text(encoding="utf-8"))
    course["status"] = "approved"
    for topic in course["topics"]:
        topic.update(changes)
    path.write_text(json.dumps(course), encoding="utf-8")
    return course


def test_manual_mode_writes_a_draft_with_real_pages_and_empty_boxes(sql_pdf, dirs):
    ai = FakeAI()
    course = run_course_pipeline(sql_pdf, "Data Analyst", generate_fn=ai, **dirs)
    assert ai.tasks == []
    assert course["slug"] == "introduction-to-sql"
    assert course["status"] == "draft"
    assert course["licence"] == ""  # a person must say what we are allowed to use
    assert [(t["title"], t["pages"]) for t in course["topics"]] == [
        ("SELECT basics", "1-2"), ("Joining tables", "3-4"), ("Grouping data", "5-6")]
    assert course["topics"][0] == {
        "topicKey": "select-basics", "title": "SELECT basics", "skillKey": "", "level": None,
        "pages": "1-2", "summary": "", "isNew": True}
    assert json.loads((dirs["courses_dir"] / "introduction-to-sql.json").read_text(encoding="utf-8")) == course


def test_ai_mode_fills_skill_level_summary_questions_and_warnings(sql_pdf, dirs):
    course = run_course_pipeline(sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=FakeAI(), **dirs)
    topic = course["topics"][1]
    assert (topic["topicKey"], topic["skillKey"], topic["level"]) == ("sql.joining-tables", "sql", 2)
    assert topic["summary"] and len(topic["questions"]) == 5
    assert topic["warnings"] == []


def test_same_pdf_twice_stops_before_any_ai_call(sql_pdf, dirs, capsys):
    ai = FakeAI()
    run_course_pipeline(sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=ai, **dirs)
    calls = len(ai.tasks)
    again = run_course_pipeline(sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=ai, **dirs)
    assert again["status"] == "exists"
    assert "already exists: introduction-to-sql" in capsys.readouterr().out
    assert len(ai.tasks) == calls


def test_ai_outage_stops_and_the_next_run_continues_at_the_same_chapter(sql_pdf, dirs):
    with pytest.raises(CoursePipelineError, match="run the same command again"):
        run_course_pipeline(sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=FakeAI(fail_at=3), **dirs)
    assert not list(dirs["courses_dir"].glob("*.json"))
    ai = FakeAI()
    course = run_course_pipeline(sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=ai, **dirs)
    assert ai.tasks == ["topic_match", "course_draft"] * 2  # chapter 1 is not paid for twice
    assert len(course["topics"]) == 3


def test_a_chapter_the_ai_cannot_draft_is_left_for_a_person(sql_pdf, dirs):
    course = run_course_pipeline(
        sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=FakeAI(fail_at=1, rejected=True), **dirs)
    assert course["topics"][0]["skillKey"] == ""
    assert "groq: down" in course["topics"][0]["warnings"][0]
    assert course["topics"][1]["skillKey"] == "sql"


def test_a_deleted_draft_is_built_again(sql_pdf, dirs):
    run_course_pipeline(sql_pdf, "Data Analyst", **dirs)
    (dirs["courses_dir"] / "introduction-to-sql.json").unlink()
    run_course_pipeline(sql_pdf, "Data Analyst", **dirs)
    assert (dirs["courses_dir"] / "introduction-to-sql.json").exists()


def test_a_damaged_progress_file_starts_over(sql_pdf, dirs):
    with pytest.raises(CoursePipelineError):
        run_course_pipeline(sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=FakeAI(fail_at=1), **dirs)
    next(dirs["runs_dir"].glob("*.json")).write_text("{half", encoding="utf-8")
    assert len(run_course_pipeline(sql_pdf, "Data Analyst", **dirs)["topics"]) == 3


def test_a_known_topic_is_reused_with_its_own_key_skill_and_level(tmp_path, sql_pdf, dirs):
    run_course_pipeline(sql_pdf, "Data Analyst", ai_mode="groq", generate_fn=FakeAI(), **dirs)
    _approve(dirs, "introduction-to-sql", level=1)
    other = make_pdf(tmp_path / "db.pdf", [FILLER] * 4,
                     [("Unit 7: Joining Tables", 0), ("Joining tables", 1), ("Indexes", 2)], title="Databases")
    topics = run_course_pipeline(other, "Backend Development", **dirs)["topics"]
    assert (topics[0]["topicKey"], topics[0]["skillKey"], topics[0]["level"], topics[0]["isNew"]) == (
        "sql.joining-tables", "sql", 1, False)
    assert topics[1]["isNew"] and topics[2]["isNew"]  # one course uses a topic once
    assert len({t["topicKey"] for t in topics}) == 3


def test_draft_topics_are_not_in_the_topic_bank(tmp_path, sql_pdf, dirs):
    run_course_pipeline(sql_pdf, "Data Analyst", **dirs)
    other = make_pdf(tmp_path / "db.pdf", [FILLER] * 2, [("Joining tables", 0), ("Indexes", 1)], title="Databases")
    assert all(t["isNew"] for t in run_course_pipeline(other, "Backend Development", **dirs)["topics"])


@pytest.mark.parametrize("title,chapters", [
    ("introduction to SQL!", [("Views", 0)]),
    ("A new edition", [("Chapter 9 Select Basics", 0), ("Joining tables", 1), ("Grouping data", 2)]),
])
def test_near_duplicate_stops_and_a_new_title_overrides(tmp_path, sql_pdf, dirs, title, chapters):
    run_course_pipeline(sql_pdf, "Data Analyst", **dirs)
    pdf = make_pdf(tmp_path / "again.pdf", [FILLER] * 3, chapters, title=title)
    with pytest.raises(CoursePipelineError, match="looks like introduction-to-sql.*--title"):
        run_course_pipeline(pdf, "Data Analyst", **dirs)
    assert run_course_pipeline(pdf, "Data Analyst", title="SQL workshop", **dirs)["slug"] == "sql-workshop"
    third = make_pdf(tmp_path / "third.pdf", [FILLER] * 5, title="x")
    with pytest.raises(CoursePipelineError, match="already used"):  # never overwrites a course file
        run_course_pipeline(third, "Data Analyst", title="SQL Workshop", **dirs)


def test_pdfs_without_headings_are_not_duplicates_of_each_other(tmp_path, dirs):
    for name in ("one", "two"):
        pdf = make_pdf(tmp_path / f"{name}.pdf", [f"{FILLER} {name}"] * 35, title=f"Notes {name}")
        course = run_course_pipeline(pdf, "Data Analyst", **dirs)
        keys = [t["topicKey"] for t in course["topics"]]
        assert keys == [f"notes-{name}-part-{i}" for i in range(1, 5)]  # "Part 1" is not a shared topic


def test_titles_that_give_the_same_key_or_no_ascii_key_stay_unique(tmp_path, dirs):
    pdf = make_pdf(tmp_path / "c.pdf", [FILLER] * 4, [("C", 0), ("C++", 1), ("C#", 2), ("\u0939\u093f\u0928\u094d\u0926\u0940", 3)], title="C family")
    keys = [t["topicKey"] for t in run_course_pipeline(pdf, "Software Engineer", **dirs)["topics"]]
    assert keys == ["c", "c-2", "c-3", "c-family-4"]


def test_contents_and_index_pages_are_not_topics(tmp_path, dirs):
    pdf = make_pdf(tmp_path / "book.pdf", [FILLER] * 5,
                   [("Table of Contents", 1), ("Joins", 2), ("Index", 4)], title="Book")
    assert [t["title"] for t in run_course_pipeline(pdf, "Data Analyst", **dirs)["topics"]] == ["Joins"]


def test_scanned_pdf_stops_with_a_clear_message(tmp_path, dirs):
    with pytest.raises(CoursePipelineError, match="scanned"):
        run_course_pipeline(make_pdf(tmp_path / "s.pdf", ["", ""]), "Data Analyst", **dirs)


def test_command_line(tmp_path, sql_pdf, dirs, monkeypatch, capsys):
    monkeypatch.setattr(pipeline, "DEFAULT_COURSES_DIR", dirs["courses_dir"])
    monkeypatch.setattr(pipeline, "DEFAULT_RUNS_DIR", dirs["runs_dir"])
    args = ["add", sql_pdf, "--domain", "Data Analyst", "--ai", "mock", "--licence", "Own work"]
    assert cli_main(args) == 0
    course = json.loads(next(dirs["courses_dir"].glob("*.json")).read_text(encoding="utf-8"))
    assert course["licence"] == "Own work" and course["topics"][0]["questions"]
    assert cli_main(args) == 0
    assert "already exists: introduction-to-sql" in capsys.readouterr().out
    assert cli_main(["add", str(tmp_path / "missing.pdf"), "--domain", "Data Analyst"]) == 1


def test_a_very_long_title_still_gives_a_usable_file_name(tmp_path, dirs):
    pdf = make_pdf(tmp_path / "long.pdf", [FILLER], [("word " * 200, 0)], title="Data " * 200)
    course = run_course_pipeline(pdf, "Data Analyst", **dirs)
    assert len(course["slug"]) <= 80 and len(course["topics"][0]["topicKey"]) <= 80


def test_section_numbers_are_not_part_of_the_topic(tmp_path, dirs):
    pdf = make_pdf(tmp_path / "n.pdf", [FILLER] * 4,
                   [("1. Introduction", 0), ("2.1 Joins", 1), ("3) Views", 2), ("3 ways to index", 3)], title="Numbers")
    assert [t["title"] for t in run_course_pipeline(pdf, "Data Analyst", **dirs)["topics"]] == [
        "Introduction", "Joins", "Views", "3 ways to index"]
