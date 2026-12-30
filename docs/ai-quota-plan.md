# AI Quota Plan

**Checked:** 29 December 2026
**Project:** AI Mentor
**Prepared by:** Subhranshu

## 1. Provider limits

| Provider / model | RPM | RPD | TPM | TPD |
|---|---:|---:|---:|---:|
| Gemini Helium (Free) | 5 | 20 | 250K | Not shown |
| Groq GPT-OSS 20B | 10 | 100 | 8K | 200K |

Gemini values are from the AI Mentor project rate-limit dashboard. Groq values are from the organisation limits page. Project-specific limits may differ.

## 2. AI calls in AI Mentor

| Operation | AI calls |
|---|---:|
| Create learning path | 0 |
| Generate outline | 1 |
| Generate one lesson | 1 |
| Generate one lesson check | 1 |
| Initial quiz | 1 |
| Retest | 1 per attempt |
| Tutor question | 1 per question |

An outline contains 4–6 topics. Generating all course content requires 1 outline, 4–6 lessons and 4–6 lesson checks: **9–13 calls**.

An initial quiz plus one topic's lesson and check uses about **3 calls**. Cached content does not need to be generated again.

These counts are based on service logic. The quiz, outline, lesson and lesson-check API routes are not yet fully connected; tutor generation is connected.

## 3. Estimated daily capacity

Using the daily request limits and assuming no other traffic:

| Usage | Gemini (20 RPD) | Groq (100 RPD) |
|---|---:|---:|
| Full course content (9–13 calls) | 1–2 | 7–11 |
| Quiz + one topic (3 calls) | 6 learners | 33 learners |

These are estimates based on request limits only. Token usage, retries and other users can reduce capacity.

## 4. Application limit and fallback

The API code defines a limit of **30 counted AI requests per learner in a rolling 60-minute window**. Cached responses are excluded by the PostgreSQL limiter. Quiz scoring is currently not implemented and does not call the AI generation service. The tutor route uses a separate in-memory 30-request limiter.

With the default retry setting, the orchestrator can make up to 4 attempts per provider. With Gemini primary and Groq backup, that can mean up to 8 provider attempts for one logical request. Retries do not create extra learner quota events, but they consume provider quota.

Consider Ollama when cloud quotas are regularly exhausted, rate limits interrupt usage, or local inference is preferable. Test speed and memory usage on the deployment machine before switching.

## 5. Follow-up work

- Update the old model IDs in the project configuration and test both providers.
- Verify the effective project limits before production use.
- Connect and test the unfinished quiz and learning-content routes.
- Review actual usage after testing with multiple learners.

**Sources:** Google AI Studio Rate Limits — https://aistudio.google.com/rate-limit
Groq Rate Limits — https://console.groq.com/docs/rate-limits
