# Security backlog

Findings not yet fixed, with their reason and the way out.

| Since | Finding | Why open | Way out |
|---|---|---|---|
| 2026-12-07 (Phase 2) | `pip-audit` skips `torch` | The CPU wheel's version is `2.15.0+cpu`, a local version PyPI does not know, so the advisory lookup fails | Audit the public version by hand on each torch bump (`uvx pip-audit -r` with `torch==<version>`), or teach the gate to strip the local suffix |
