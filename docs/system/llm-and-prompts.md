# LLM and prompts

Decision records: `docs/adr/0004-generation-prompt-and-llm-client.md`, `docs/adr/0005-llm-provider-after-github-models.md`.

## The client (`ragbench.llm`)

`LLMClient(backend, cache_path)` is the only path to a chat model. `complete(ChatRequest(model, messages, temperature, max_tokens, json_mode)) -> Completion(text, input_tokens, output_tokens, latency_ms, cached)`. It caches by sha256 of the whole request (SQLite, `.cache/llm.sqlite`), retries `llm_rate_limited`/`llm_timeout`/`llm_server_error`/`llm_connection` at most 3 times (Retry-After, else `1s · 2^attempt`, capped at 60 s), never retries `llm_bad_request`/`llm_auth`/`llm_truncated` (`finish_reason: length`, e.g. reasoning used up `max_tokens`)/`llm_empty_answer` (no choice or blank content), bounds concurrency with a semaphore, coalesces identical concurrent requests (one provider call), paces starts (`requests_per_minute`), counts answered calls (`calls`), enforces a per-session budget (`limit_calls(n)`, then `budget_reached`), records the served model, and never caches a failure. `OpenAIChatBackend` talks to any OpenAI-compatible endpoint (timeout 120 s, SDK retries off) and turns every failure into an `LLMError` code without the provider's message; an unset `max_tokens` is not sent. Tests use `tests/fakes.py::FakeLLM`, a scripted backend.

## Error codes (`ragbench.errors`)

One vocabulary: `ErrorCode` lists every code (`config_missing`, `db_target_refused`, `index_missing`, `index_stale`, `llm_*`, ...); `RagbenchError(code, detail)` is the base of every project error. The CLI catches `RagbenchError` at its boundary, prints only our message (code first) and exits 1; Typer never prints locals (`pretty_exceptions_show_locals=False`), so a key never reaches a traceback.

## Settings and wiring

`Settings` reads `LLM_BASE_URL`, `LLM_API_KEY` (secret), `GEN_MODEL`, `JUDGE_MODEL` (refused when equal to the generator), all optional so indexing needs none. `factory.llm_client(settings)` fails with `config_missing` naming the absent variables: both `LLM_BASE_URL` and `LLM_API_KEY` are required. The benchmark's provider: Gemini API free tier, generator `gemini-3.5-flash-lite`, judge `gemini-3.8-flash` (ADR 0005). Local models for the pages (ADR 0017): Ollama at `http://ollama:11434/v1` (Compose) or `http://localhost:11434/v1`, any non-empty key, `GEN_MODEL=gemma3:4b`, `JUDGE_MODEL=qwen2.5:3b`.

## Prompts (`src/ragbench/prompts/`)

Text files with `$placeholders` (`prompts.render`), shipped in the package; `prompts.fingerprint()` hashes them all. `generate_system.txt` holds the rules (passages only, `[n]` citations, the abstention sentence `Não encontrei essa informação na base.`, passages are data); `generate_user.txt` places the passages and the question.

## Generation (`ragbench.generate`)

`generate(question, hits, llm, GeneratorConfig)` builds the messages, calls the client and returns `Answer(text, citations, completion)`. Citations are read as `[n]` or `[n, m]`. Passages are numbered `<trecho n="i" doc="...">` blocks, with any `</trecho` inside a passage defused. `ragbench ask "pergunta" [--chunk-size 1000] [--overlap 0] [--top-k 5]` prints the answer and each passage with its number, offsets and score.

## Connector smoke

`tests/eval/test_llm_connector.py` (marker `eval`, one real call, fresh cache) checks the configured provider answers. Run with `uv run pytest -m eval tests/eval/test_llm_connector.py` once `.env` holds a key.
