# Security backlog

Findings not yet fixed, with their reason and the way out.

| Since | Finding | Why open | Way out |
|---|---|---|---|
| 2026-12-07 (Phase 2) | `pip-audit` skips `torch` | The CPU wheel's version is `2.15.0+cpu`, a local version PyPI does not know, so the advisory lookup fails | Audit the public version by hand on each torch bump (`uvx pip-audit -r` with `torch==<version>`), or teach the gate to strip the local suffix |
| 2026-12-07 (Phase 9) | A Codespaces forwarded port made public exposes the API's reading routes | Codespaces lets the owner change port visibility | Model routes now need `RAGBENCH_API_TOKEN` (ADR 0012), so a public port no longer spends the key; keep port 8000 private anyway |
| 2026-12-08 (ADR 0014) | An uploaded document leaves derived data on the API container's disk: vectors (keyed by hash, no text) in the embedding cache and model answers, which may quote it, in the response cache | The caches are content-addressed and shared with the benchmark; nothing else stores the upload | On the tester's machine (ADR 0016) the caches stay in the local `state` volume or `.cache/`; `docker compose --profile app down -v` or deleting `.cache/` removes them |
| 2026-12-07 (Railway) | Anyone with the token can spend the owner's quota; no rate limit per client | The token is shared, not per user | Mitigated by ADR 0016: no hosted copy, the API listens on 127.0.0.1 only and each tester uses their own key and token; add per-client limits before any shared deployment |
