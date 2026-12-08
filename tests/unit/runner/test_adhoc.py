"""Measuring an uploaded document: retrieval on every configuration, and optionally
generation and judges on one. Fakes, no network; nothing is written to runs/."""

from pathlib import Path

import pytest

from ragbench.embeddings import CachedEmbedder
from ragbench.errors import RagbenchError
from ragbench.ingest import Document
from ragbench.llm import ChatRequest, LLMClient, LLMError
from ragbench.prompts import load
from ragbench.runner.adhoc import DOC_ID, AdhocQuestion, UploadRejected, measure, read_upload
from tests.fakes import FakeEmbedder, FakeLLM
from tests.unit.runner.conftest import CORPUS, failing_after, make_grid, respond

DOC = Document(DOC_ID, CORPUS, "upload")
ANSWERABLE = AdhocQuestion(
    "posso desistir da compra fora do estabelecimento?",
    "pode desistir do contrato no prazo de sete dias",
)
UNANSWERABLE = AdhocQuestion("qual o prazo de reembolso de passagem aérea?")


def embedder(tmp_path: Path) -> tuple[CachedEmbedder, FakeEmbedder]:
    inner = FakeEmbedder("fake-embedder")
    return CachedEmbedder(inner, tmp_path / "emb.sqlite"), inner


def client(tmp_path: Path, backend: FakeLLM) -> LLMClient:
    return LLMClient(backend, tmp_path / "llm.sqlite", sleep=lambda s: None)


def test_retrieval_is_measured_on_every_configuration_without_a_model(tmp_path: Path) -> None:
    grid = make_grid(tmp_path)
    cached, _ = embedder(tmp_path)
    other = AdhocQuestion("qual o prazo para reclamar de vício aparente?", "caduca em trinta dias")

    result = measure(DOC, [ANSWERABLE, other], grid, cached)

    assert [r["config_id"] for r in result["retrieval"]] == [
        c.config_id for c in grid.run_configs()
    ]
    for row in result["retrieval"]:
        for metric in ("recall", "hit", "mrr"):
            interval = row[metric]
            assert interval.n == 2
            assert 0.0 <= interval.low <= interval.mean <= interval.high <= 1.0
    assert result["generation"] is None


def test_a_question_the_document_cannot_answer_stays_out_of_retrieval(tmp_path: Path) -> None:
    cached, _ = embedder(tmp_path)
    result = measure(DOC, [ANSWERABLE, UNANSWERABLE], make_grid(tmp_path), cached)

    assert [q["answerable"] for q in result["questions"]] == [True, False]
    for row in result["retrieval"]:
        assert row["recall"].n == 1
        assert row["per_question"][1] is None


@pytest.mark.parametrize(
    "evidence",
    ["um trecho que o documento não tem", "consumidor"],  # absent; found more than once
)
def test_evidence_not_found_once_is_refused_naming_the_question(
    tmp_path: Path, evidence: str
) -> None:
    cached, inner = embedder(tmp_path)
    with pytest.raises(UploadRejected) as refused:
        measure(DOC, [ANSWERABLE, AdhocQuestion("outra?", evidence)], make_grid(tmp_path), cached)
    assert refused.value.code == "evidence_not_found"
    assert refused.value.question == 2
    assert inner.calls == []


def test_no_question_is_refused(tmp_path: Path) -> None:
    cached, _ = embedder(tmp_path)
    with pytest.raises(UploadRejected) as refused:
        measure(DOC, [], make_grid(tmp_path), cached)
    assert refused.value.code == "upload_invalid"


def test_generating_and_judging_on_one_configuration(tmp_path: Path) -> None:
    grid = make_grid(tmp_path)
    chosen = grid.run_configs()[-1].config_id
    cached, _ = embedder(tmp_path)
    backend = FakeLLM(responder=respond)

    result = measure(DOC, [ANSWERABLE, UNANSWERABLE], grid, cached, client(tmp_path, backend),
                     generate_with=chosen)  # fmt: skip

    generation = result["generation"]
    assert generation["config_id"] == chosen
    assert generation["error"] is None
    answered, abstained = generation["rows"]
    assert answered["answer"] == "Sim, conforme o trecho [1]."
    assert answered["scores"]["faithfulness"] == 0.5
    assert answered["scores"]["coverage"] is None  # no key points: coverage is not judged
    assert answered["quality"] == 0.5
    assert abstained["scores"]["correct_abstention"] == 1.0
    assert abstained["quality"] == 1.0
    assert generation["quality"].mean == 0.75
    assert generation["quality"].n == 2
    assert len(backend.requests) <= 3 * 2


def test_generation_above_the_call_budget_is_refused_before_anything(tmp_path: Path) -> None:
    grid = make_grid(tmp_path, limits={"max_calls": 5})
    cached, inner = embedder(tmp_path)
    backend = FakeLLM(responder=respond)
    with pytest.raises(RagbenchError) as refused:
        measure(DOC, [ANSWERABLE, UNANSWERABLE], grid, cached, client(tmp_path, backend),
                generate_with=grid.run_configs()[0].config_id)  # fmt: skip
    assert refused.value.code == "budget_exceeded"
    assert inner.calls == []
    assert backend.requests == []


def test_generating_without_a_provider_is_config_missing(tmp_path: Path) -> None:
    grid = make_grid(tmp_path)
    cached, _ = embedder(tmp_path)
    with pytest.raises(RagbenchError) as refused:
        measure(
            DOC, [ANSWERABLE], grid, cached, None, generate_with=grid.run_configs()[0].config_id
        )
    assert refused.value.code == "config_missing"


def test_an_unknown_configuration_is_refused(tmp_path: Path) -> None:
    cached, _ = embedder(tmp_path)
    backend = FakeLLM(responder=respond)
    with pytest.raises(UploadRejected) as refused:
        measure(DOC, [ANSWERABLE], make_grid(tmp_path), cached, client(tmp_path, backend),
                generate_with="fixed-1-0-k9")  # fmt: skip
    assert refused.value.code == "upload_invalid"


def test_a_failing_provider_keeps_retrieval_and_answered_questions(tmp_path: Path) -> None:
    grid = make_grid(tmp_path)
    cached, _ = embedder(tmp_path)
    backend = failing_after(3)  # the first question's three calls, then the provider is down

    result = measure(DOC, [ANSWERABLE, UNANSWERABLE], grid, cached, client(tmp_path, backend),
                     generate_with=grid.run_configs()[0].config_id)  # fmt: skip

    assert len(result["retrieval"]) == len(grid.run_configs())
    generation = result["generation"]
    assert generation["error"] == "llm_server_error"
    assert len(generation["rows"]) == 1


def test_a_truncated_answer_is_a_counted_error(tmp_path: Path) -> None:
    def truncating(request: ChatRequest) -> "str | LLMError":
        if request.messages[0]["content"] == load("generate_system"):
            return LLMError("llm_truncated")
        return respond(request)

    grid = make_grid(tmp_path)
    cached, _ = embedder(tmp_path)
    result = measure(DOC, [ANSWERABLE, UNANSWERABLE], grid, cached,
                     client(tmp_path, FakeLLM(responder=truncating)),
                     generate_with=grid.run_configs()[0].config_id)  # fmt: skip

    generation = result["generation"]
    assert generation["error"] is None
    assert [r["generation"]["error"] for r in generation["rows"]] == ["llm_truncated"] * 2
    assert generation["errors"] == 2
    assert generation["quality"] is None


@pytest.mark.parametrize(
    "question", [AdhocQuestion("x" * 1001), AdhocQuestion("cabe?", "y" * 2001)]
)
def test_a_question_or_evidence_too_long_is_refused(
    tmp_path: Path, question: AdhocQuestion
) -> None:
    cached, inner = embedder(tmp_path)
    with pytest.raises(UploadRejected) as refused:
        measure(DOC, [ANSWERABLE, question], make_grid(tmp_path), cached)
    assert (refused.value.code, refused.value.question) == ("upload_invalid", 2)
    assert inner.calls == []


def test_a_text_upload_becomes_a_normalised_document() -> None:
    doc = read_upload("contrato.md", "Cláusula 1.\r\n\r\n\r\nPrazo de 7 dias.  ".encode(), 1000)
    assert doc.doc_id == DOC_ID
    assert doc.text == "Cláusula 1.\n\nPrazo de 7 dias."


def test_an_html_upload_keeps_only_visible_text() -> None:
    raw = b"<html><head><script>x()</script></head><body><p>Prazo</p><p>7 dias</p></body></html>"
    assert read_upload("pagina.HTML", raw, 1000).text == "Prazo\n\n7 dias"


def test_a_document_over_the_limit_is_refused() -> None:
    with pytest.raises(UploadRejected) as refused:
        read_upload("grande.txt", b"a" * 1001, 1000)
    assert refused.value.code == "upload_too_large"


@pytest.mark.parametrize(
    ("name", "raw"),
    [("planilha.pdf", b"%PDF-1.7"), ("latin1.txt", "ação".encode("latin-1")),
     ("vazio.txt", b"  \n\n "), ("sem-extensao", b"texto")],
)  # fmt: skip
def test_an_unreadable_document_is_refused(name: str, raw: bytes) -> None:
    with pytest.raises(UploadRejected) as refused:
        read_upload(name, raw, 1000)
    assert refused.value.code == "upload_invalid"
