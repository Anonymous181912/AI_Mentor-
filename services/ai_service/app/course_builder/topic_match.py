"""T1-5: match extracted chapter titles to the existing topic bank.

Input : chapters (from T1-1) + topic_bank (list of existing topic names)
Output: same chapters, each enriched with
        matched_topic (str or None), similarity (0.0-1.0), is_new_topic (bool)

Similarity >= threshold (default 0.85) means reuse the existing topic
instead of creating a duplicate.
"""

import re
from difflib import SequenceMatcher

DEFAULT_THRESHOLD = 0.85


def _normalise(name):
    """Lowercase, drop punctuation, collapse extra spaces."""
    cleaned = re.sub(r"[^\w\s]", "", str(name).lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def match_topics(chapters, topic_bank, threshold=DEFAULT_THRESHOLD):
    """Enrich each chapter with its best topic-bank match."""
    bank = [(name, _normalise(name)) for name in (topic_bank or []) if str(name).strip()]
    results = []
    for chapter in chapters:
        title_norm = _normalise(chapter.get("title", ""))
        best_name, best_score = None, 0.0
        for name, name_norm in bank:
            score = SequenceMatcher(None, title_norm, name_norm).ratio()
            if score > best_score:
                best_name, best_score = name, score
        enriched = dict(chapter)
        if best_name is not None and best_score >= threshold:
            enriched["matched_topic"] = best_name
            enriched["is_new_topic"] = False
        else:
            enriched["matched_topic"] = None
            enriched["is_new_topic"] = True
        enriched["similarity"] = round(best_score, 3)
        results.append(enriched)
    return results