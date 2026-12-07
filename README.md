# rag-bench

Uma régua para RAG: não basta o chatbot responder, é preciso provar com número que a resposta veio do documento, que o trecho certo foi recuperado e qual configuração funciona melhor.

> **Aviso:** demonstração técnica. O corpus de exemplo (Código de Defesa do Consumidor) é usado só para avaliar recuperação e respostas; nada aqui é orientação jurídica.

Em construção — especificação em [`docs/SPEC.md`](docs/SPEC.md), regras do projeto em [`AGENTS.md`](AGENTS.md).

## Desenvolvimento

```bash
uv sync
docker compose up -d          # Postgres 17 + pgvector em 127.0.0.1:5432
uv run gate --tier T2         # guards, ruff, mypy, testes unitários afetados
uv run ragbench run experiments/grid.yaml --stage retrieval   # estágio 1, sem modelo
uv run ragbench report runs/<id>                              # site/ a partir dos arquivos da execução
uv run ragbench judge sample runs/<id-dev> --n 40             # itens para rótulo humano (data/human_labels/)
uv run ragbench judge agreement                               # concordância e kappa do juiz
uv run uvicorn ragbench.api:app                               # API e playground em http://127.0.0.1:8000
```

> Enquanto nenhuma pergunta do golden set estiver revisada (`reviewed: true`), `ragbench run` recusa com `golden_empty`: só perguntas revisadas por humano são avaliadas.

## Changelog

- Fase 0: fundação — uv, ruff, mypy, pytest, script de gates, guards, `Settings`, pgvector local, CI.
- Fase 1: ingestão (`.md`, `.txt`, `.html`), normalização, `FixedChunker` com offsets, corpus do CDC, `ragbench ingest --dry-run`.
- Fase 2: embeddings (e5 local ou API compatível com OpenAI) com cache SQLite, pgvector (HNSW, cosseno) e store em memória, guard do banco, `ragbench index`.
- Fase 3: recuperação, `LLMClient` único (cache, retries, códigos de erro), prompt de geração PT-BR com citações e abstenção, `ragbench ask`. Provedor: Gemini API free tier (o GitHub Models foi descontinuado em 30/07/2026).
- Fase 4: schema do golden set, `ragbench golden validate` e `golden stats`, 70 perguntas rascunhadas (todas `reviewed: false`, aguardando revisão humana).
- Fase 5: métricas de recuperação, juízes LLM com JSON validado e `judge_error`, detector de abstenção, `METRICS_VERSION` e o passo `metrics-version` do gate T3.
- Fase 6: runner `ragbench run` — estágio 1 só de recuperação, shortlist, estágio 2 com geração e juízes, orçamento de chamadas, disjuntor, retomada (`--resume`), manifesto, `results.jsonl` e `summary.json`.
- Fase 7: bootstrap e comparação pareada, nota de qualidade, `ragbench report` gera `site/index.html` (estático, sem JavaScript), `site/summary.md` e `site/quality.svg`.
- Fase 8: `ragbench judge sample` (amostra cega do split `dev` para rótulo humano) e `ragbench judge agreement` (concordância e kappa de Cohen por tipo, com IC 95%); `ragbench run --split`; seção de confiabilidade do juiz no relatório.
- Fase 9: API local FastAPI (`POST /ask` com avaliação opcional na hora, `GET /runs`, `GET /runs/{id}`, `/site/` e um playground em formulário), playground estático `site/playground.html` publicado com o relatório e devcontainer para Codespaces.
- Fase 10: workflows `eval-smoke` (smoke de 15 perguntas `dev` no código do PR e da `main`, com comentário no PR) e `eval-full` (grade completa retomável dia a dia, publicação no Pages só manual, com checagem de publicação e ambiente `github-pages`); `ragbench compare`, `ragbench report --for-pages`, `ragbench run --continue`. Construídos e checados estaticamente; ainda não rodaram (dependem de cobrança do GitHub, do secret `LLM_API_KEY` e do golden set revisado).

## Measurement changelog

- METRICS_VERSION 6 (Fase 10): nenhum número muda. A grade aceita uma lista explícita de perguntas (o smoke) e o manifesto registra `limit` e `corpus_public`, que decidem o que pode ser publicado (ADR 0011).
- METRICS_VERSION 5 (Fase 9): nenhum número muda. O cache de embeddings passa a aceitar várias threads (a API atende em paralelo) e o nome da grade só aceita letras, dígitos, `_` e `-` (faz parte do id da execução). A versão sobe porque esses arquivos estão no caminho da medição.
- METRICS_VERSION 4 (Fase 8): o manifesto registra a impressão digital dos prompts do juiz; concordância juiz × humano e kappa de Cohen por tipo de decisão, com IC 95% reamostrando perguntas (ADR 0010).
- METRICS_VERSION 3 (Fase 7): IC 95% por bootstrap em toda média, nota de qualidade por pergunta, ranking com comparação pareada ("empate técnico" quando o intervalo inclui zero), evidência e texto dos trechos nas linhas da execução (ADR 0009).
- METRICS_VERSION 2 (Fase 6): grade em dois estágios com shortlist escolhida no `dev`, unidade (configuração, pergunta), erros contados à parte da média e sinalização acima de 5% de erros, custo só da geração (ADR 0008).
- METRICS_VERSION 1 (Fase 5): primeira versão da medição — cobertura de evidência por sobreposição ≥ 0,5, Recall@k, Hit@k, MRR, juízes de fidelidade, cobertura e abstenção (ADR 0007). Inclui tudo das fases 1–4.
- Fase 1: normalização do texto e regras de corte do `FixedChunker` definidas (ADR 0001). Ainda sem `METRICS_VERSION` nem execuções; nenhum número muda.
- Fase 2: modelo de embeddings padrão, prefixos do e5, busca por cosseno com HNSW (`ef_search = 400`) (ADR 0003). Sem execuções; nenhum número muda.
- Fase 3: prompt de geração e formato dos trechos (ADR 0004); provedor e modelos Gemini (ADR 0005). Sem execuções; nenhum número muda.
- Fase 4: schema do golden set e localização de evidências por texto (ADR 0006); 70 perguntas rascunhadas, 0 revisadas.

## Lessons learned

_Nada ainda._
