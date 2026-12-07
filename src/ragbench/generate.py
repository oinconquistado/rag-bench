"""Answering a question from retrieved passages, with [n] citations."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from ragbench.config import GeneratorConfig
from ragbench.llm import ChatRequest, Completion, LLMClient
from ragbench.prompts import load, render
from ragbench.store.base import ScoredChunk

ABSTENTION = "Não encontrei essa informação na base."
NO_PASSAGES = "(nenhum trecho foi recuperado)"
_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass(frozen=True)
class Answer:
    text: str
    citations: list[int]
    completion: Completion


def format_passages(hits: Sequence[ScoredChunk]) -> str:
    """Number passages 1..n inside <trecho> delimiters a passage cannot close."""
    blocks = []
    for n, hit in enumerate(hits, start=1):
        text = hit.chunk.text.replace("</trecho", "< /trecho")
        blocks.append(f'<trecho n="{n}" doc="{hit.chunk.doc_id}">\n{text}\n</trecho>')
    return "\n\n".join(blocks) or NO_PASSAGES


def build_messages(question: str, hits: Sequence[ScoredChunk]) -> tuple[dict[str, str], ...]:
    user = render("generate_user", passages=format_passages(hits), question=question)
    return (
        {"role": "system", "content": load("generate_system")},
        {"role": "user", "content": user},
    )


def citations(text: str, passages: int) -> list[int]:
    """Distinct passage numbers cited as [n] or [n, m], sorted, ignoring out-of-range ones."""
    found = (int(n) for group in _CITATION.findall(text) for n in group.split(","))
    return sorted({n for n in found if 1 <= n <= passages})


def generate(
    question: str, hits: Sequence[ScoredChunk], llm: LLMClient, config: GeneratorConfig
) -> Answer:
    request = ChatRequest(
        model=config.model,
        messages=build_messages(question, hits),
        temperature=config.temperature,
        max_tokens=config.max_tokens,
    )
    completion = llm.complete(request)
    return Answer(completion.text, citations(completion.text, len(hits)), completion)
