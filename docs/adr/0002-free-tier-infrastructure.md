# ADR 0002 — Run everything on GitHub's free tier

- Status: accepted; decisions 3–4 amended by ADR 0005 (GitHub Models was retired on 2026-07-30); decision 5 by ADR 0012; decisions 1, 3 and 5 by ADR 0013 (CI, the scheduled evaluation and the report moved to Railway)
- Date: 2026-12-07
- Amends: SPEC §8 (experiment), §9 (report), §10 (CI/CD), Phase 9 (playground)

## Context

The project must cost nothing to run and to show. With a **public** repository, GitHub gives unlimited Actions minutes (6 h per job, 20 parallel jobs), service containers for pgvector, `actions/cache` (10 GB, evicted after 7 days unused), artifacts (up to 90 days), Pages and the GitHub Models free tier through `GITHUB_TOKEN`. Embeddings (e5-small) run on the runner's CPU with no limit. The one bottleneck is the GitHub Models rate limit (per minute and per day, lower for stronger models; check the current numbers in the GitHub Models docs, they change). The SPEC's full grid (~50 test questions × 8 configs, about 1,200 generation and judge calls) does not fit in one day of that quota.

## Decision

1. **Public repository.** Private repositories have a monthly Actions quota and need a paid plan for Pages.
2. **Two-stage grid.** *Stage 1* sweeps many index configurations (chunk sizes, overlaps, top-k, the structural chunker) with the retrieval metrics only: local embeddings, no LLM calls. *Stage 2* generates and judges answers only for the best 3–4 configurations of stage 1. To keep "tune on `dev`, report on `test`", the stage-2 shortlist is chosen from **stage-1 results on the `dev` split**; both stages are reported on `test`. The grid file names both stages; the runner and the report treat them as one run.
3. **The full evaluation runs across days.** `eval-full.yml` can run on a daily schedule until the grid is complete: each run spends at most the day's quota (`--max-calls`), the content-addressed LLM cache keeps what is done, and the next run resumes. A daily run also keeps `actions/cache` from expiring; the cache is uploaded as an artifact too, as a backup. The schedule is **opt-in**: it does nothing unless the user turns it on (a repository variable), per AGENTS.md rule 10.
4. **Optional local generator.** A small model (3–8B) served by Ollama on the runner's CPU generates answers with no rate limit, one job per configuration; the GitHub Models quota then goes to the judge, where model strength matters most. The judge stays a different, stronger model. This opens a later experiment: free local model vs API model, quality lost per cost saved.
5. **No hosted API.** GitHub does not host the FastAPI app. Pages carries a **static playground** built from run files: pick a question, compare each configuration's answer and retrieved passages side by side. A Codespaces devcontainer lets anyone run the real API with their own free quota.
6. **Escape hatch.** If a full grid must finish in minutes, a key for another OpenAI-compatible provider goes in a secret; the client is the same, only `LLM_BASE_URL` changes.

## Consequences

- The runner needs a stage-1 mode with no LLM client at all, and a shortlist step; Phase 6 plans it.
- The report shows a stage-1 retrieval chart over many configurations next to the stage-2 quality chart; Phase 7 plans it.
- Phase 9 builds the static playground into the Pages site and adds `.devcontainer/`; the FastAPI app stays for local use.
- Phase 10's `eval-full.yml` gets the opt-in schedule, the cache artifact and a per-run call budget.
- Results in the README may come from a grid finished over several days; the manifest records every run that contributed.
