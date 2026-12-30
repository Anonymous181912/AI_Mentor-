from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

_CHUNK_SIZE = 65536  # 64 KB chunks to keep RAM footprint tiny on large PDFs


def compute_sha256(pdf_path: Path) -> str:
    """Return the 64-character lowercase SHA-256 hex digest of a file's raw bytes."""
    hasher = hashlib.sha256()
    with pdf_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK_SIZE), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def normalize_text(text: str) -> str:
    """Lowercase text and strip all punctuation and redundant whitespace."""
    without_punct = re.sub(r"[^\w\s]", "", text.lower())
    return re.sub(r"\s+", " ", without_punct).strip()


def slugify(text: str, fallback: str = "untitled-course") -> str:
    """Convert a course or chapter title into a kebab-case slug (a-z, 0-9): the only form the seed step accepts."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower())[:80].strip("-") or fallback


def load_courses(courses_dir: Path) -> list[dict]:
    """Read all valid course JSON files from db/seeds/courses/."""
    if not courses_dir.exists():
        return []

    courses: list[dict] = []
    for path in sorted(courses_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            payload.setdefault("slug", path.stem)
            courses.append(payload)
    return courses


def find_exact_duplicate(sha256_hash: str, courses_dir: Path) -> str | None:
    """Return the matching course slug if sourceSha256 matches any saved course."""
    target = sha256_hash.lower().strip()
    if not target:
        return None

    for course in load_courses(courses_dir):
        saved_hash = str(course.get("sourceSha256", "")).lower().strip()
        if saved_hash and saved_hash == target:
            return str(course["slug"])
    return None


def find_near_duplicate(
    title: str,
    chapter_titles: list[str],
    courses_dir: Path,
    threshold: float = 0.80,
) -> str | None:
    """
    Return the matching course slug if:
      1) Normalized title matches an existing course's normalized title, OR
      2) 80% or more of chapter titles match an existing course's topic/chapter titles.
         Needs 3 titles: one shared "Introduction" does not make two courses the same.
    """
    norm_title = normalize_text(title)
    norm_chapters = {normalize_text(ch) for ch in chapter_titles if normalize_text(ch)}

    for course in load_courses(courses_dir):
        slug = str(course["slug"])

        saved_title = normalize_text(str(course.get("title", "")))
        if norm_title and saved_title and norm_title == saved_title:
            return slug

        raw_topics = course.get("topics") or []
        saved_chapters = {
            normalize_text(str(item.get("title", "")))
            for item in raw_topics
            if isinstance(item, dict) and normalize_text(str(item.get("title", "")))
        }
        if len(norm_chapters) >= 3 and saved_chapters:
            overlap_ratio = len(norm_chapters & saved_chapters) / len(norm_chapters)
            if overlap_ratio >= threshold:
                return slug

    return None
