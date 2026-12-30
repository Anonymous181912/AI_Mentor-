import pytest

from app.course_builder.draft import MAX_CHARS, draft_chapter, split_chapter_words
from app.generation import GenerationError
from app.providers import get_backup, get_primary
from app.schemas import GenerationRequest, GenerationResult

TOPIC = {"topicKey": "joins", "title": "Joins", "skillKey": "", "level": None, "summary": ""}
SOURCE = "An inner join keeps matching rows from both tables."


def _ai(seen, summary="Joins keep matching rows.", answer="Matching rows"):
    def generate(request, providers=None):
        seen.append((request, [p.name for p in providers]))
        if request.task == "topic_match":
            data = {"skill_key": "sql", "level": 2}
        else:
            part = sum(1 for r, _ in seen if r.task == "course_draft")
            data = {"summary": summary, "questions": [
                {"prompt": f"part {part} q{i}", "options": [answer, "b", "c", "d"], "correct_index": 0} for i in range(5)]}
        return GenerationResult(success=True, data=data, prompt_version="v2", provider="groq")
    return generate


def test_manual_mode_makes_no_ai_call():
    seen = []
    assert draft_chapter(TOPIC, SOURCE, "manual", generate_fn=_ai(seen)) == TOPIC
    assert seen == []


def test_chosen_mode_picks_the_provider_and_only_chapter_text_is_sent():
    seen = []
    topic = draft_chapter(TOPIC, SOURCE, "groq", generate_fn=_ai(seen))
    assert [r.task for r, _ in seen] == ["topic_match", "course_draft"]
    assert all(names[0] == "groq" and r.chapter_text == SOURCE for r, names in seen)
    assert (topic["skillKey"], topic["level"], topic["warnings"]) == ("sql", 2, [])


def test_long_chapter_goes_in_parts_and_questions_come_from_every_part():
    seen = []
    topic = draft_chapter(TOPIC, "matching rows token " * 2200, "groq", generate_fn=_ai(seen))
    assert [r.task for r, _ in seen].count("course_draft") == 3
    assert {q["prompt"].split(" q")[0] for q in topic["questions"]} == {"part 1", "part 2", "part 3"}
    assert len(topic["questions"]) == 5


def test_harishs_checks_run_on_the_draft():
    topic = draft_chapter(TOPIC, SOURCE, "groq", generate_fn=_ai([], "Mail a@b.com", "Photosynthesis makes glucose"))
    text = " | ".join(topic["warnings"])
    assert "email" in text and "not found in the chapter" in text


def test_empty_chapter_is_flagged_without_an_ai_call():
    seen = []
    assert "no text" in draft_chapter(TOPIC, "  ", "groq", generate_fn=_ai(seen))["warnings"][0]
    assert seen == []


def test_outage_is_raised_but_a_rejected_answer_is_left_for_a_person():
    def fail(rejected):
        def generate(request, providers=None):
            raise GenerationError("Try again in a moment", ["reason"], rejected=rejected)
        return generate
    with pytest.raises(GenerationError):
        draft_chapter(TOPIC, SOURCE, "groq", generate_fn=fail(False))
    assert "reason" in draft_chapter(TOPIC, SOURCE, "groq", generate_fn=fail(True))["warnings"][0]


@pytest.mark.parametrize("word", ["token", "parameterisation", "x" * 50_000])
def test_every_part_fits_the_request_limits(word):
    parts = split_chapter_words(f"{word} " * 3500)
    assert all(len(p.split()) <= 3000 and len(p) <= MAX_CHARS for p in parts)
    for part in parts[:3]:
        GenerationRequest(task="course_draft", chapterText=part)


def test_split_empty_text():
    assert split_chapter_words("   ") == []


@pytest.mark.parametrize("mode,backup", [("mock", "mock"), ("gemini", "groq"), ("groq", "gemini")])
def test_a_real_mode_never_falls_back_to_made_up_answers(mode, backup):
    assert (get_primary(mode).name, get_backup(mode).name) == (mode, backup)
