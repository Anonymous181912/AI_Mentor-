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

These counts are based on service logic. All these routes are connected.

### Building one course from a PDF

| Mode | AI calls |
|---|---:|
| `--ai manual` | 0 |
| Chapter that matches a topic we already have | 0 |
| New chapter, up to 3,000 words | 2 (one to suggest the skill and level, one to draft) |
| Each further 3,000 words of a long chapter | 1 more |

A 10-chapter course with short chapters is about **20 calls**: a whole day of the Gemini Helium free
limit, or a fifth of Groq's. On Groq the 8K tokens per minute limit is reached first: a full 3,000-word
part is about 4K tokens, so expect the run to stop. Its progress is saved; run the same command again
after a minute and it continues at the same chapter.

## 3. Estimated daily capacity

Using the daily request limits and assuming no other traffic:

| Usage | Gemini (20 RPD) | Groq (100 RPD) |
|---|---:|---:|
| Full course content (9–13 calls) | 1–2 | 7–11 |
| Quiz + one topic (3 calls) | 6 learners | 33 learners |

These are estimates based on request limits only. Token usage, retries and other users can reduce capacity.

## 4. Application limit and fallback

The API code defines a limit of **30 counted AI requests per learner in a rolling 60-minute window**. Cached responses are excluded by the PostgreSQL limiter. Quiz scoring runs in our own code and makes no AI call. The tutor route uses a separate in-memory 30-request limiter.

With the default retry setting, the orchestrator can make up to 4 attempts per provider. Gemini and Groq back each other up, so that can mean up to 8 provider attempts for one logical request. A real mode never falls back to the mock: if both fail, the learner sees "Try again in a moment". Retries do not create extra learner quota events, but they consume provider quota.

Consider Ollama when cloud quotas are regularly exhausted, rate limits interrupt usage, or local inference is preferable. Test speed and memory usage on the deployment machine before switching.

## 5. Follow-up work

- The model IDs are updated (`gemini-3.8-flash`, `openai/gpt-oss-20b`). Test Gemini with a real key; Groq was tested in PR #37.
- The Gemini limits above are for Gemini Helium. Check the limits of `gemini-3.8-flash`, our default, on the same page.
- Verify the effective project limits before production use.
- Review actual usage after testing with multiple learners.

**Sources:** Google AI Studio Rate Limits — https://aistudio.google.com/rate-limit
Groq Rate Limits — https://console.groq.com/docs/rate-limits
