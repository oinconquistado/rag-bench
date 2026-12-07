# Evaluation

Retrieval metrics are deterministic (Evidence Recall@k, Hit@k, MRR by character overlap ≥ 0.5 of the evidence). Answer metrics come from an LLM judge answering Pydantic-validated JSON (faithfulness, key-point coverage, abstention), with `judge_error` counted in the denominator. Every score carries a 95% bootstrap interval; paired bootstrap decides "empate técnico". Status: not built yet (SPEC Phases 5 and 7).
