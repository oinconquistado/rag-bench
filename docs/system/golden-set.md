# Golden set

Hand-written, human-reviewed questions in `data/golden/cdc.yaml`. Evidence is marked by quote (a substring of the document), not chunk id; `ragbench golden validate` locates each quote and records its offsets. Categories: factual, multi_trecho, coloquial, nao_respondivel. Splits: `dev` (tuning) and `test` (published numbers). Only `reviewed: true` questions are evaluated, and only a human sets that flag. Status: not built yet (SPEC Phase 4).
