# ADR 0005 — LLM provider: Gemini API free tier (GitHub Models was retired)

- Status: accepted
- Date: 2026-12-07
- Amends: SPEC §4 and §10, ADR 0002 (decisions 3 and 4)

## Context

The SPEC and ADR 0002 planned GitHub Models through `GITHUB_TOKEN`. GitHub's documentation states that **GitHub Models was fully retired on 2026-07-30** (playground, catalog, inference API, BYOK); its inference endpoint now answers a bare `OK`. The client is OpenAI-compatible, so only configuration changes.

## Decision

- **Provider:** the Gemini API's OpenAI-compatible endpoint, `https://generativelanguage.googleapis.com/v1beta/openai/`, key from Google AI Studio in `LLM_API_KEY` (a repository secret in Actions).
- **Generator:** `gemini-3.5-flash-lite`. **Judge:** `gemini-3.8-flash`, a different and stronger model (config refuses a judge equal to the generator). Both are stable and free-tier eligible on the AI Studio docs read on 2026-12-07.
- **Free-tier consequences, accepted:** limits are per Google Cloud project and the daily quota resets at midnight Pacific; ADR 0002's two-stage grid and multi-day resumable full run stay, now against this quota. Free-tier content may be used by Google to improve its products; the corpus is public legislation and the golden set holds no personal data, so this is acceptable. Paid tiers do not have this clause.
- Ollama remains possible by configuration (`LLM_BASE_URL=http://localhost:11434/v1`) but is not used now.

## Consequences

- `eval-smoke.yml` and `eval-full.yml` (Phase 10) use a `LLM_API_KEY` secret instead of `permissions: models: read`.
- Gemini 3+ models always reason; reasoning may count against `max_tokens`. The first real calls verify the 512-token default and whether `response_format: json_object` is accepted (the docs only document schema-based structured output).
- Model ids are dated facts: re-check the AI Studio models page before a full run.
