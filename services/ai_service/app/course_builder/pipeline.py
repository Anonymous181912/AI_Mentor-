from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

from ..providers.base import Provider
from ..providers.gemini import GeminiProvider
from ..providers.groq import GroqProvider
from ..providers.mock import MockProvider
from .fingerprint import (
    compute_sha256,
    find_exact_duplicate,
    find_near_duplicate,
    slugify,
)

SERVICE_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_COURSES_DIR = REPO_ROOT / "db" / "seeds" / "courses"
DEFAULT_RUNS_DIR = SERVICE_ROOT / ".course_runs"

StepHook = Callable[[dict], dict]


class CoursePipelineError(Exception):
    """Raised when the pipeline stops due to duplicate detection or invalid input."""


def _resolve_provider(ai_mode: str, provider: Provider | None = None) -> Provider | None:
    """Return the configured Provider instance, or None for manual/local-stub modes."""
    if provider is not None:
        return provider

    mode = ai_mode.lower().strip()
    if mode in {"manual", "ollama"}:
        return None
    if mode == "mock":
        return MockProvider()
    if mode == "gemini":
        return GeminiProvider()
    if mode == "groq":
        return GroqProvider()
    raise ValueError(f"Unsupported AI mode: {ai_mode}")


def _save_checkpoint(run_file: Path, state: dict) -> None:
    """Atomically write run progress JSON so partial writes never corrupt state."""
    run_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = run_file.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp_path.replace(run_file)


def _extract_outline_plain(pdf_path: Path) -> dict:
    """
    Plain-Python fallback outline extractor (used until T1-1 chapter splitter is wired).
    Reads literal PDF text strings or falls back to the cleaned PDF filename.
    """
    raw = pdf_path.read_bytes()
    chunks = re.findall(rb"\(([^()]{3,120})\)", raw)
    lines = [
        c.decode("latin-1", errors="ignore").strip()
        for c in chunks
    ]
    lines = [line for line in lines if any(ch.isalpha() for ch in line)]

    fallback_title = pdf_path.stem.replace("-", " ").replace("_", " ").strip().title()
    title = lines[0] if lines else (fallback_title or "Untitled Course")

    chapters = [
        line for line in lines[1:]
        if re.match(r"^(chapter|unit|module|section|\d+[\.\)])\s+", line, re.IGNORECASE)
    ]
    if not chapters:
        chapters = lines[1:6] if len(lines) > 1 else [f"{title} Overview"]

    return {"title": title, "chapters": chapters}


def _build_draft_topics(
    title: str,
    chapters: list[str],
    domain: str,
    ai_mode: str,
    provider: Provider | None,
) -> list[dict]:
    """Generate Section 6.5 topic entries (uses AI provider when enabled, else deterministic)."""
    skill_prefix = slugify(domain).split("-")[0] or "general"

    if provider is not None and ai_mode.lower() not in {"manual", "ollama"}:
        prompt = (
            f"Generate structured course topics JSON for '{title}' "
            f"(domain: '{domain}'). Chapters: {chapters}"
        )
        try:
            raw = provider.generate(prompt=prompt, task="course_topics", timeout=30.0)
            if isinstance(raw, dict) and isinstance(raw.get("topics"), list) and raw["topics"]:
              return raw["topics"]
        except ValueError: 
            pass

    topics: list[dict] = []
    for idx, chapter in enumerate(chapters, start=1):
        ch_slug = slugify(chapter)
        topics.append(
            {
                "topicKey": f"{skill_prefix}.{ch_slug}",
                "title": chapter,
                "skillKey": skill_prefix,
                "level": 1 if idx == 1 else 2,
                "pages": f"{(idx - 1) * 8 + 1}-{idx * 8}",
                "summary": "",
                "isNew": idx > 1,
            }
        )
    return topics


def run_course_pipeline(
    pdf_path: str | Path,
    domain: str,
    ai_mode: str = "manual",
    courses_dir: Path | None = None,
    runs_dir: Path | None = None,
    provider: Provider | None = None,
    step_hooks: dict[int, StepHook] | None = None,
) -> dict:
    """
    Fixed-order course builder pipeline with step-level checkpointing:
      Step 1: SHA-256 fingerprint & exact duplicate check (zero AI calls).
      Step 2: Outline extraction & near-duplicate check (title or >=80% chapter match).
      Step 3: Topic/draft structuring via configured AI mode (or manual skeleton).
      Step 4: Write Section 6.5 draft JSON to db/seeds/courses/<slug>.json.
    """
    pdf = Path(pdf_path).resolve()
    if not pdf.exists() or not pdf.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf}")

    target_courses = Path(courses_dir) if courses_dir else DEFAULT_COURSES_DIR
    target_runs = Path(runs_dir) if runs_dir else DEFAULT_RUNS_DIR
    hooks = step_hooks or {}

    # Step 1: Compute SHA-256 and stop immediately if exact course already exists
    sha256_hash = compute_sha256(pdf)
    existing_slug = find_exact_duplicate(sha256_hash, target_courses)
    if existing_slug:
        print(f"already exists: {existing_slug}")
        return {"status": "exists", "slug": existing_slug, "sourceSha256": sha256_hash}

    run_file = target_runs / f"{sha256_hash[:16]}.json"
    if run_file.exists():
        state = json.loads(run_file.read_text(encoding="utf-8"))
    else:
        state = {
            "sourceSha256": sha256_hash,
            "sourceFile": pdf.name,
            "domain": domain,
            "aiMode": ai_mode,
            "completedSteps": [],
            "data": {},
        }

    if 1 not in state["completedSteps"]:
        if 1 in hooks:
            state["data"] = hooks[1](state["data"])
        state["completedSteps"].append(1)
        _save_checkpoint(run_file, state)

    # Step 2: Extract outline and check near-duplicates
    if 2 not in state["completedSteps"]:
        if 2 in hooks:
            state["data"] = hooks[2](state["data"])
        else:
            outline = _extract_outline_plain(pdf)
            state["data"]["title"] = outline["title"]
            state["data"]["chapters"] = outline["chapters"]

        near_slug = find_near_duplicate(
            title=state["data"].get("title", ""),
            chapter_titles=state["data"].get("chapters", []),
            courses_dir=target_courses,
        )
        if near_slug:
            print(f"already exists: {near_slug}")
            raise CoursePipelineError(f"already exists: {near_slug}")

        state["completedSteps"].append(2)
        _save_checkpoint(run_file, state)

    # Step 3: Build topics using selected AI mode (resumes here if stopped after Step 2)
    if 3 not in state["completedSteps"]:
        if 3 in hooks:
            state["data"] = hooks[3](state["data"])
        else:
            active_provider = _resolve_provider(ai_mode, provider=provider)
            state["data"]["topics"] = _build_draft_topics(
                title=state["data"]["title"],
                chapters=state["data"]["chapters"],
                domain=domain,
                ai_mode=ai_mode,
                provider=active_provider,
            )

        state["completedSteps"].append(3)
        _save_checkpoint(run_file, state)

    # Step 4: Write Section 6.5 draft JSON to db/seeds/courses/<slug>.json
    title = state["data"]["title"]
    slug = slugify(title)
    course_json = {
        "slug": slug,
        "title": title,
        "domain": domain,
        "sourceFile": pdf.name,
        "sourceSha256": sha256_hash,
        "licence": "Own work, AI Mentor team",
        "status": "draft",
        "aiMode": ai_mode,
        "topics": state["data"].get("topics", []),
    }

    if 4 not in state["completedSteps"]:
        if 4 in hooks:
            state["data"] = hooks[4](state["data"])
        target_courses.mkdir(parents=True, exist_ok=True)
        output_path = target_courses / f"{slug}.json"
        output_path.write_text(json.dumps(course_json, indent=2), encoding="utf-8")
        state["data"]["outputPath"] = str(output_path)
        state["completedSteps"].append(4)
        _save_checkpoint(run_file, state)

    print(f"created draft course: {slug}")
    return course_json
