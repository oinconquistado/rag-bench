# rag-bench

Uma régua para RAG: não basta o chatbot responder, é preciso provar com número que a resposta veio do documento, que o trecho certo foi recuperado e qual configuração funciona melhor.

> **Aviso:** demonstração técnica. O corpus de exemplo (Código de Defesa do Consumidor) é usado só para avaliar recuperação e respostas; nada aqui é orientação jurídica.

Em construção — especificação em [`docs/SPEC.md`](docs/SPEC.md), regras do projeto em [`AGENTS.md`](AGENTS.md).

## Desenvolvimento

```bash
uv sync
docker compose up -d          # Postgres 17 + pgvector em 127.0.0.1:5432
uv run gate --tier T2         # guards, ruff, mypy, testes unitários afetados
```

## Changelog

- Fase 0: fundação — uv, ruff, mypy, pytest, script de gates, guards, `Settings`, pgvector local, CI.
- Fase 1: ingestão (`.md`, `.txt`, `.html`), normalização, `FixedChunker` com offsets, corpus do CDC, `ragbench ingest --dry-run`.

## Measurement changelog

- Fase 1: normalização do texto e regras de corte do `FixedChunker` definidas (ADR 0001). Ainda sem `METRICS_VERSION` nem execuções; nenhum número muda.

## Lessons learned

_Nada ainda._
