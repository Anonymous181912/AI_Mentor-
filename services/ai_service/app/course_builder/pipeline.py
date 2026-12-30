"""T1-2: runs the Course Builder steps in a fixed order.

1. Fingerprint: stop if this exact PDF is already a course (no AI call).
2. Read the chapters; stop if the course looks like a saved one.
3. Match each chapter to the topic bank; new topics can get an AI draft.
4. Write the draft course file for a person to review.

Progress is saved after every step and every drafted chapter, so a stopped run continues.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from ..generation import GenerationError, generate
from .draft import draft_chapter
from .extract import extract_chapters
from .fingerprint import (
    compute_sha256,
    find_exact_duplicate,
    find_near_duplicate,
    normalize_text,
    slugify,
)
from .topic_match import load_topic_bank, match_topics

SERVICE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_COURSES_DIR = SERVICE_ROOT.parent.parent / "db" / "seeds" / "courses"
DEFAULT_RUNS_DIR = SERVICE_ROOT / ".course_runs"

_NUMBERING = re.compile(
    r"^(?:(?:chapter|unit|module|part|section)\s+(?:[0-9]+|[ivxlcdm]+)\b[\s:.\-\u2013\u2014]*|(?:\d+\.)+\d*\s+|\d+\)\s+)",
    re.IGNORECASE,
)
_NOT_TOPICS = {
    "front matter", "cover", "title page", "copyright", "contents", "table of contents", "preface",
    "foreword", "acknowledgements", "acknowledgments", "bibliography", "references", "index",
}


class CoursePipelineError(Exception):
    """The run stopped; the message tells a person what to do next."""


def _save_progress(run_file: Path, state: dict) -> None:
    """Atomically write run progress JSON so partial writes never corrupt state."""
    run_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = run_file.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(state), encoding="utf-8")
    tmp_path.replace(run_file)


def _load_progress(run_file: Path, wanted: dict) -> dict:
    """Continue a stopped run of the same command; anything else (or a damaged file) starts over."""
    try:
        state = json.loads(run_file.read_text(encoding="utf-8"))
        if state["run"] == wanted and not state["done"]:
            return state
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"run": wanted, "done": False, "topics": []}


def _read_course(pdf: Path, title: str | None, courses_dir: Path) -> dict:
    """Step 2: title, slug and chapters, or a clear reason to stop."""
    result = extract_chapters(str(pdf))
    if result["status"] != "ok":
        raise CoursePipelineError(result["message"])
    course_title = title or result["title"] or re.sub(r"[-_]+", " ", pdf.stem).strip() or "Untitled course"
    chapters = []
    for chapter in result["chapters"]:
        name = _NUMBERING.sub("", chapter["title"]).strip()
        if normalize_text(name) not in _NOT_TOPICS:
            # A heading that is only a number ("Part 1") says nothing about the content: never match on it.
            chapters.append({**chapter, "title": name or chapter["title"], "named": bool(name)})
    if not chapters:
        raise CoursePipelineError("No chapters with content were found in this PDF.")

    slug = slugify(course_title)
    if not title:  # a person who types a title has decided that this is a different course
        similar = find_near_duplicate(course_title, [c["title"] for c in chapters if c["named"]], courses_dir)
        if similar:
            raise CoursePipelineError(
                f"This looks like {similar} (same title or chapters). "
                'If it is a different course, run again with --title "A different title".'
            )
    if (courses_dir / f"{slug}.json").exists():
        raise CoursePipelineError(f"The name {slug} is already used. Choose another one with --title.")
    return {"title": course_title, "slug": slug, "chapters": chapters}


def _build_topic(chapter: dict, position: int, course_slug: str, bank: dict, used: set, draft: Callable) -> dict:
    """Step 3 for one chapter: reuse the topic from the bank, or propose a new one."""
    pages = f"{chapter['start_page']}-{chapter['end_page']}"
    match = match_topics([chapter], list(bank))[0]["matched_topic"] if chapter["named"] else None
    if match and bank[match]["topicKey"] not in used:
        known = bank[match]
        return {**{k: known[k] for k in ("topicKey", "title", "skillKey", "level")},
                "pages": pages, "summary": "", "isNew": False}

    topic = draft({"topicKey": "", "title": chapter["title"], "skillKey": "", "level": None,
                   "pages": pages, "summary": "", "isNew": True}, chapter["text"])
    name = slugify(chapter["title"], fallback=str(position))
    if not chapter["named"] or name == str(position):
        name = f"{course_slug}-{name}"
    key = base = f"{topic['skillKey']}.{name}" if topic["skillKey"] else name
    taken = used | {t["topicKey"] for t in bank.values()}
    number = 2
    while key in taken:
        key, number = f"{base}-{number}", number + 1
    return {**topic, "topicKey": key}


def run_course_pipeline(
    pdf_path: str | Path,
    domain: str,
    ai_mode: str = "manual",
    courses_dir: Path | None = None,
    runs_dir: Path | None = None,
    title: str | None = None,
    licence: str = "",
    generate_fn: Callable[..., Any] = generate,
) -> dict:
    """Build one draft course file from a PDF. Raises CoursePipelineError when a person must act."""
    pdf = Path(pdf_path).resolve()
    if not pdf.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf}")
    courses = Path(courses_dir or DEFAULT_COURSES_DIR)

    sha256_hash = compute_sha256(pdf)
    existing_slug = find_exact_duplicate(sha256_hash, courses)
    if existing_slug:
        print(f"already exists: {existing_slug}")
        return {"status": "exists", "slug": existing_slug, "sourceSha256": sha256_hash}

    run_file = Path(runs_dir or DEFAULT_RUNS_DIR) / f"{sha256_hash[:16]}.json"
    state = _load_progress(run_file, {"sha256": sha256_hash, "aiMode": ai_mode, "title": title})
    if "course" not in state:
        state["course"] = _read_course(pdf, title, courses)
        _save_progress(run_file, state)

    course, topics = state["course"], state["topics"]
    bank = load_topic_bank(courses)
    for position, chapter in enumerate(course["chapters"][len(topics):], start=len(topics) + 1):
        try:
            topics.append(_build_topic(
                chapter, position, course["slug"], bank, {t["topicKey"] for t in topics},
                lambda topic, text: draft_chapter(topic, text, ai_mode, generate_fn),
            ))
        except GenerationError as exc:
            raise CoursePipelineError(
                f"The AI is not answering (chapter {position} of {len(course['chapters'])}: "
                f"{'; '.join(dict.fromkeys(exc.details)) or exc}). Your progress is saved: "
                "run the same command again to continue, or use --ai manual."
            ) from exc
        _save_progress(run_file, state)

    course_json = {
        "slug": course["slug"],
        "title": course["title"],
        "domain": domain,
        "sourceFile": pdf.name,
        "sourceSha256": sha256_hash,
        "licence": licence,
        "status": "draft",
        "aiMode": ai_mode,
        "topics": topics,
    }
    courses.mkdir(parents=True, exist_ok=True)
    output_path = courses / f"{course['slug']}.json"
    output_path.write_text(json.dumps(course_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    state["done"] = True
    _save_progress(run_file, state)

    print(f"created draft course: {course['slug']} ({len(topics)} topics)\n"
          f"Next: open {output_path}, fill every empty skillKey, level and licence, "
          'fix any warnings, then set "status" to "approved".')
    return course_json
