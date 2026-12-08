"""The one vocabulary of error codes. Errors carry a code, never a provider's prose."""

from typing import Literal

ErrorCode = Literal[
    "access_denied",
    "budget_exceeded",
    "budget_reached",
    "config_missing",
    "cross_site_refused",
    "db_target_refused",
    "db_unreachable",
    "evidence_not_found",
    "index_missing",
    "golden_empty",
    "index_stale",
    "judge_invalid_json",
    "labels_exist",
    "labels_invalid",
    "llm_auth",
    "llm_bad_request",
    "llm_connection",
    "llm_empty_answer",
    "llm_rate_limited",
    "llm_server_error",
    "llm_timeout",
    "llm_truncated",
    "not_publishable",
    "run_incomplete",
    "run_mismatch",
    "run_not_found",
    "sample_test_split",
    "site_not_found",
    "static_not_found",
    "upload_invalid",
    "upload_too_large",
]


class RagbenchError(Exception):
    """Base error: `code` is the stable token; `detail` is our own text, never echoed input."""

    def __init__(self, code: ErrorCode, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code: ErrorCode = code
