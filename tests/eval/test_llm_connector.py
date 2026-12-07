"""Connector smoke: one real call to the configured OpenAI-compatible provider.

Costs one call. Runs only with `-m eval` and LLM_* settings in the environment.
"""

from pathlib import Path

import pytest

from ragbench import factory
from ragbench.config import Settings
from ragbench.llm import ChatRequest

pytestmark = pytest.mark.eval


def test_the_configured_provider_answers(tmp_path: Path) -> None:
    settings = Settings()
    assert settings.gen_model is not None
    llm = factory.llm_client(settings, cache=tmp_path / "llm.sqlite")
    request = ChatRequest(
        settings.gen_model,
        ({"role": "user", "content": "Responda apenas com a palavra: ok"},),
        temperature=0.0,
        max_tokens=5,
    )
    completion = llm.complete(request)
    assert completion.text.strip()
    assert completion.output_tokens > 0
