# rag-bench

Uma régua para RAG: não basta o chatbot responder, é preciso provar com número que a resposta veio do documento, que o trecho certo foi recuperado e qual configuração funciona melhor, com intervalo de confiança.

> **Aviso:** demonstração técnica. O corpus de exemplo (Código de Defesa do Consumidor) é usado só para avaliar recuperação e respostas; nada aqui é orientação jurídica.

## O problema

Num RAG comum, ninguém sabe dizer se a resposta veio do documento ou foi alucinação, se o trecho certo estava entre os recuperados, ou se trecho de 500 caracteres é melhor que de 1000 e se top-k 3 basta. A resposta costuma ser "parece bom". O rag-bench troca o "parece" por número.

O caso de uso é um **chatbot de atendimento em português**, como os que vão para o WhatsApp e a central de ajuda: por isso o conjunto de perguntas tem perguntas coloquiais, com erro de digitação, e perguntas que o bot **deve se recusar a responder**.

## Como funciona

1. **Corpus** público (o CDC, `data/corpus/`), normalizado e cortado em trechos com offsets (`doc.text[início:fim] == trecho`).
2. **Embeddings** locais (`intfloat/multilingual-e5-small`) em **pgvector** (HNSW, cosseno), com cache por conteúdo.
3. **Golden set** (`data/golden/cdc.yaml`): pergunta, resposta esperada, pontos-chave e a evidência citada literalmente no corpus; categorias factual, multi-trecho, coloquial e não respondível; splits `dev` (ajuste) e `test` (números publicados). Só perguntas revisadas por um humano entram na medição.
4. **Recuperação** medida sem modelo: Recall@k, Hit@k e MRR, por sobreposição de offsets com a evidência.
5. **Geração** com citação dos trechos e frase fixa de abstenção; **juízes LLM** (um modelo diferente do gerador) medem fidelidade, cobertura dos pontos-chave e abstenção, sempre em JSON validado.
6. **Grade em dois estágios:** todas as configurações (tamanho do trecho × sobreposição × top-k) passam pela recuperação; as melhores no `dev` passam pela geração e pelos juízes no `test`.
7. **Estatística:** IC de 95% por bootstrap em toda média; a 1ª e a 2ª colocadas são comparadas de forma pareada e, se o intervalo da diferença incluir zero, o resultado é **"empate técnico"**, nunca "venceu". Erros contam à parte, nunca como zero.
8. **Relatório** estático (`site/`): resumo, qualidade por configuração com barras de erro, Pareto qualidade × custo, quebra por categoria, divergências entre as duas melhores com a evidência destacada, confiabilidade do juiz, manifesto e um playground com todas as respostas.

## Resultados

**Ainda não há números publicados.** As 70 perguntas do golden set foram rascunhadas e aguardam revisão humana (`reviewed: false`); a régua só mede perguntas revisadas, e os números deste README virão de uma grade completa no split `test` da `METRICS_VERSION` vigente. Quando houver:

- **Gráfico principal:** `site/quality.svg` (qualidade por configuração, com IC 95%).
- **Achados:** qual configuração venceu, ou entre quais houve empate técnico, e por quê (categoria por categoria).
- **Concordância do juiz:** concordância e κ de Cohen entre o juiz e rótulos humanos cegos, por tipo de decisão.

## Como rodar

Pré-requisitos: [uv](https://docs.astral.sh/uv/), Docker e uma chave gratuita da Gemini API ([Google AI Studio](https://aistudio.google.com/)). No plano gratuito, o Google pode usar o conteúdo enviado para melhorar seus produtos; o corpus é legislação pública e o golden set não tem dados pessoais.

```bash
git clone https://github.com/oinconquistado/rag-bench && cd rag-bench
uv sync
cp .env.example .env
# preencha no .env:
#   LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
#   LLM_API_KEY=<sua chave>
#   GEN_MODEL=gemini-3.5-flash-lite
#   JUDGE_MODEL=gemini-3.8-flash
docker compose up -d                                   # Postgres 17 + pgvector em 127.0.0.1:5432
uv run ragbench golden validate                        # evidências localizadas no corpus
uv run ragbench run experiments/grid.yaml --stage retrieval   # estágio 1: recuperação, sem modelo
uv run ragbench run experiments/grid.yaml --limit 10   # estágio 2 em 10 perguntas do test
uv run ragbench report runs/<id>                       # abra site/index.html no navegador
```

- **Antes de rodar:** revise perguntas do golden set e marque `reviewed: true` (é uma tarefa humana), **nos dois splits**: a grade escolhe as configurações finalistas com as perguntas do `dev` e mede no `test`. Sem perguntas revisadas, `ragbench run` recusa com `golden_empty`. As 15 perguntas do smoke (`experiments/smoke.yaml`) são as primeiras a revisar: elas destravam o eval smoke.
- **Custo antes de gastar:** toda execução com modelo diz quantas chamadas fará antes de começar. Com `--limit 10` são cerca de 160 (10 perguntas × 4 configurações × 4 chamadas), acima do teto padrão de 60: o comando recusa com `budget_exceeded` e mostra a estimativa. Para aceitar, repita com `--max-calls 160`; para gastar só a cota do dia, use `--stop-at-budget` e continue depois com `--continue`.
- Uma pergunta avulsa: `uv run ragbench index --chunk-size 1000 --overlap 0` e depois `uv run ragbench ask "posso desistir de uma compra feita pela internet?"`.
- API e playground: defina `RAGBENCH_API_TOKEN` no `.env` (sem ele, a API recusa perguntas com `access_denied`), rode `uv run uvicorn ragbench.api:app` e abra http://127.0.0.1:8000. A mesma API roda no Railway (ADR 0012), fechada pelo token.
- Validação do juiz: `uv run ragbench run experiments/grid.yaml --split dev`, `uv run ragbench judge sample runs/<id> --n 40`, rotule a coluna `human` de `data/human_labels/pending.csv` e rode `uv run ragbench judge agreement`.
- Codespaces: o `.devcontainer/` instala tudo; cadastre `LLM_API_KEY` e `RAGBENCH_API_TOKEN` como secrets do Codespaces e mantenha a porta 8000 privada.

## Regras da medição

- Ajuste no `dev`, publique no `test`; olhar falhas do `test` para mexer em prompt é vazamento.
- Toda execução registra `METRICS_VERSION` e um hash da medição; execuções de versões diferentes não são comparadas.
- Nenhuma nota sem IC 95%; diferença cujo intervalo pareado inclui zero é "empate técnico".
- O juiz nunca é o gerador; erros do juiz ou da geração ficam no denominador, numa coluna própria, e acima de 5% a configuração é sinalizada.
- Execuções são imutáveis; o relatório é gerado só a partir dos arquivos da execução.

Detalhes em [`docs/SPEC.md`](docs/SPEC.md), nas decisões de [`docs/adr/`](docs/adr/) e nas regras de [`AGENTS.md`](AGENTS.md).

## Limitações

- **Golden set pequeno:** cerca de 70 perguntas, 21 no `dev`. Intervalos largos são esperados; diferenças de 2 a 3 pontos costumam ser ruído.
- **Juiz LLM:** é um modelo avaliando outro. Sua concordância com humanos é medida (Fase 8), mas os rótulos de fidelidade cobrem só as afirmações que o juiz extraiu.
- **Um corpus, um idioma, um chunker:** CDC em português, cortes por tamanho fixo. Chunker estrutural, busca híbrida, reranker e reescrita de consulta ficam para a v2.
- **Plano gratuito:** a grade completa pode levar vários dias de cota; os workflows de CI ainda não rodaram.

## Próximos passos

- GitHub Action reutilizável para qualquer chatbot avaliar a si mesmo em cada PR.
- Gerador de variações coloquiais (estilo WhatsApp) para revisão humana.
- Novas dimensões da grade: busca híbrida, reranker e comparação de geradores por custo por resposta correta.
- Relatório em PDF, sem jargão, para o cliente final.

## In English

rag-bench is a measuring stick for retrieval-augmented generation on a Brazilian Portuguese customer-support use case. It scores retrieval deterministically (Recall@k, Hit@k, MRR against human-located evidence), scores answers with an LLM judge that is validated against blind human labels (agreement and Cohen's kappa), and compares configurations (chunk size, overlap, top-k) with 95% bootstrap intervals: a difference whose paired interval includes zero is reported as a tie. No results are published yet: the golden set awaits human review. Run it with `uv sync`, `docker compose up -d` and `uv run ragbench run experiments/grid.yaml`; see "Como rodar" above. A technical demo, not legal advice.

## Desenvolvimento

```bash
uv run gate --tier T2     # guards, ruff, mypy, testes unitários afetados (veja AGENTS.md › Change tiers)
uv run pytest             # unitários (sem rede)
uv run pytest -m integration   # pgvector + e5 (docker compose up -d antes)
```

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
- Fase 11: README completo (problema, como funciona, como rodar, regras da medição, limitações, próximos passos, resumo em inglês); resultados marcados como pendentes até a revisão do golden set e a primeira grade completa.
- API hospedada no Railway (só produção), fechada por `RAGBENCH_API_TOKEN`; `ragbench index-grid` constrói os índices da grade; `Dockerfile` da API.

## Measurement changelog

- METRICS_VERSION 7 (API no Railway): nenhum número muda. `Settings` ganha `RAGBENCH_API_TOKEN`, que só a API lê (ADR 0012); a versão sobe porque `config.py` é caminho de medição.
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

- **Provedor por configuração, não por código.** O GitHub Models, previsto na especificação, foi descontinuado antes da primeira chamada; como o cliente é um só (compatível com OpenAI), trocar para a Gemini API foi mudar `base_url` e modelos.
- **Um teste que passa no código antigo não testa nada.** Vários testes novos foram rodados contra o commit anterior para provar que falhavam; dois precisaram ser refeitos porque passavam pelos motivos errados.
- **Teste a régua de ponta a ponta.** Com linhas montadas à mão, a nota de qualidade parecia certa; um teste pelo runner mostrou que um bot que se recusa a responder tudo tirava 1,00.
- **Recurso compartilhado entre threads quebra em produção, não no teste.** O cache SQLite de embeddings funcionava em cada requisição de teste e falharia com o serviço único da API; só um teste com o mesmo objeto em várias threads mostrou isso.
- **IDs por timestamp colidem.** Duas execuções iniciadas no mesmo segundo apontavam para a mesma pasta; agora a segunda ganha sufixo.
