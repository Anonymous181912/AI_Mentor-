"""T1-4: the optional AI step. Suggest a skill and level, draft a summary and 5 check questions."""
from typing import Any, Callable

from ..generation import GenerationError, generate
from ..providers import get_backup, get_primary
from ..schemas import GenerationRequest
from .checks import check_draft

MAX_WORDS = 3000
MAX_CHARS = 20_000  # the limit of GenerationRequest.chapter_text
MATCH_WORDS = 500  # enough to name the skill; keeps free-tier token limits for the draft


def split_chapter_words(text: str, max_words: int = MAX_WORDS, max_chars: int = MAX_CHARS) -> list[str]:
    """Split on words so that every part fits one AI call."""
    parts, current, size = [], [], 0
    for word in text.split():
        word = word[:max_chars]
        if current and (len(current) == max_words or size + len(word) > max_chars):
            parts.append(" ".join(current))
            current, size = [], 0
        current.append(word)
        size += len(word) + 1
    if current:
        parts.append(" ".join(current))
    return parts


def draft_chapter(
    topic: dict[str, Any],
    chapter_text: str,
    ai_mode: str,
    generate_fn: Callable[..., Any] = generate,
) -> dict[str, Any]:
    """Fill the empty boxes of a new topic from its chapter text. Manual mode leaves them for a person.

    Raises GenerationError when the AI is down, so the run can stop and continue later. When the
    AI answers but the answer is rejected, the topic is returned with a warning instead.
    """
    if ai_mode == "manual":
        return topic
    parts = split_chapter_words(chapter_text)
    if not parts:
        return {**topic, "warnings": ["This chapter has no text to draft from"]}

    providers = (get_primary(ai_mode), get_backup(ai_mode))

    def ask(task: str, text: str) -> dict:
        return generate_fn(GenerationRequest(task=task, chapterText=text), providers=providers).data

    try:
        match = ask("topic_match", split_chapter_words(parts[0], MATCH_WORDS)[0])
        drafts = [ask("course_draft", part) for part in parts]
    except GenerationError as exc:
        if not exc.rejected:
            raise
        return {**topic, "warnings": [f"No AI draft, please fill this in by hand: {exc.details[-1]}"]}

    # One question from each part in turn, so a long chapter is covered from start to end.
    questions = [q for group in zip(*(d["questions"] for d in drafts)) for q in group][:5]
    drafted = {
        **topic,
        "skillKey": match["skill_key"],
        "level": match["level"],
        "summary": " ".join(d["summary"].strip() for d in drafts),
        "questions": questions,
    }
    return {**drafted, "warnings": check_draft(drafted, chapter_text)}
