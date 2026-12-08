# ADR 0017 — Local models (Ollama) for the pages

- Status: accepted
- Date: 2026-12-08
- Amends ADR 0005 (Gemini as the only provider in use) and the remote-only rule of 2026-12-08

## Context

A tester runs the project on their own machine (ADR 0016). Without a provider key they see retrieval only. The owner wants answers and the judge to work with no key and no cost, on a local GPU. The benchmark's numbers must not change: they come from the grid's models (Gemini), on the `test` split.

## Decision

1. **Ollama as a Compose service.** `--profile ollama` runs it on the CPU; `--profile ollama-gpu` on an NVIDIA GPU, requested by CDI (`nvidia.com/gpu=all`): the host needs the nvidia-container-toolkit, and no Docker runtime change (`--gpus` failed on Docker 29 here). A one-shot `ollama-models` service pulls the generator and the judge into the `ollama` volume, and the API waits for it. The port is published on `127.0.0.1` only.
2. **Default local models:** the generator is `gemma3:4b` and the judge `qwen2.5:3b`. They are different models, and both fit together in 6 GB of VRAM. The other way round was tried first: as the generator, `qwen2.5:3b` often answered with a bare citation (`[1]`), which the pipeline reads as an abstention; `gemma3:4b` answered every demo question in full, with citations.
3. **Configuration only.** `LLM_BASE_URL=http://ollama:11434/v1` (or `http://localhost:11434/v1` from `uv`), with any non-empty `LLM_API_KEY`, because Ollama ignores it. The one OpenAI-compatible client is unchanged.
4. **The pages honour `GEN_MODEL`/`JUDGE_MODEL`.** `api.deps.pages_grid` replaces the grid's generator and judge models for the playground and the upload page, and validates the grid again so the judge still differs from the generator. `ragbench run` reads the grid file and never these settings, so no run and no README number moves.

## Consequences

- A 3B judge errs more than the benchmark's judge. The pages are a demonstration; the benchmark's judge reliability is measured with the grid's models.
- The first start downloads about 5 GB of models; a CPU-only machine answers in tens of seconds per question.
- Remote providers keep working unchanged by configuration.
