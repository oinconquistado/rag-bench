# rag-bench — Especificação para implementação com Claude Code

> Uma régua para RAG: não basta o chatbot responder, é preciso provar com número que a resposta veio do documento, que o trecho certo foi recuperado e qual configuração funciona melhor.

---

## Como usar este documento

1. Crie o repositório `rag-bench` e salve este arquivo como `docs/SPEC.md`.
2. Salve o `AGENTS.md` na raiz e crie um `CLAUDE.md` com a seção 14 (ele importa o `AGENTS.md`).
3. Implemente **uma fase por vez**. Para cada fase, abra o Claude Code em plan mode e peça:
   > Leia `docs/SPEC.md` e implemente a **Fase N**. Apresente o plano antes de codar. Ao final, rode lint e testes e confira cada critério de aceite.
4. Siga o fluxo do `AGENTS.md`: plano YAML em `.plan/`, cenários BDD, testes primeiro, gates do tier, merge em `development`. Só então siga para a próxima fase.
5. Decisões que mudarem o plano viram um ADR (registro de decisão) em `docs/adr/`. Não edite a SPEC em silêncio.

---

## 1. Problema e objetivo

Num RAG comum, ninguém sabe dizer:
- se a resposta veio do documento ou foi alucinação;
- se o trecho certo estava entre os recuperados;
- se chunk de 500 é melhor que de 1000, ou se top-k 3 basta.

Hoje a resposta costuma ser "parece bom". O **rag-bench** troca o "parece" por número, com intervalo de confiança.

**Contexto de mercado.** O caso de uso escolhido é um **chatbot de atendimento em português**, o tipo de bot que agências e empresas brasileiras colocam no WhatsApp e na central de ajuda. Por isso o conjunto de perguntas inclui perguntas coloquiais, com erro de digitação, e perguntas que o bot **deve se recusar a responder**.

**O que o projeto prova no portfólio:** domínio do ciclo completo de RAG, avaliação rigorosa (incluindo avaliar o próprio avaliador) e decisões documentadas com dados.

---

## 2. Escopo

### Dentro do escopo (v1)
- Ingestão, chunking, embeddings e banco vetorial (pgvector).
- Geração de respostas com citação dos trechos e instrução de abstenção.
- Conjunto de referência (golden set) versionado, escrito e revisado à mão.
- Métricas de recuperação (determinísticas) e de resposta (LLM como juiz).
- Grade de experimentos com comparação estatística e relatório HTML estático.
- Validação do juiz contra rótulos humanos.
- CLI, API FastAPI mínima com playground, CI no GitHub Actions e relatório no GitHub Pages.

### Fora do escopo (v1)
- Reranker, busca híbrida (BM25 com vetor), reescrita de consulta. Ficam para a v2 como novas dimensões da grade.
- Autenticação, multiusuário, painel hospedado.
- Fine-tuning de qualquer modelo.

---

## 3. Corpus de demonstração

**Recomendado: Código de Defesa do Consumidor (Lei 8.078/1990)**, opcionalmente com a LGPD (Lei 13.709/2018).

Motivos:
- Texto de lei não tem proteção de direito autoral (Lei 9.610/98, art. 8º, IV), então pode ser versionado no repositório.
- Encaixa no cenário de atendimento: "comprei online e me arrependi, posso devolver?" (art. 49), "o produto veio com defeito, qual o prazo?" (arts. 18 e 26).
- A estrutura em artigos facilita marcar o trecho de evidência, e permite um experimento interessante: chunk de tamanho fixo contra chunk por artigo.

Fonte: texto compilado em planalto.gov.br, salvo em `data/corpus/` como `.md` ou `.txt` limpo, com a URL de origem e a data de coleta em `data/corpus/SOURCES.md`.

> O README deve deixar claro que é uma demonstração técnica e não orientação jurídica.

O código deve aceitar **qualquer** corpus (`.md`, `.txt`, `.html`), e o CDC é só o exemplo.

---

## 4. Stack

| Camada | Escolha | Observação |
|---|---|---|
| Linguagem | Python 3.12 | gerenciado com **uv** |
| CLI | Typer | `ragbench ...` |
| API | FastAPI + Uvicorn | playground local |
| Modelos de dados | Pydantic v2 | configs, golden set, resultados |
| Banco vetorial | Postgres 17 + **pgvector** | imagem `pgvector/pgvector:pg17`, service container no Actions |
| Embeddings (padrão) | `intfloat/multilingual-e5-small` local (sentence-transformers) | gratuito, determinístico e bom em português; exige os prefixos `query: ` e `passage: ` |
| Embeddings (alternativa) | qualquer API compatível com OpenAI | GitHub Models, OpenAI |
| LLM (geração e juiz) | **cliente único compatível com OpenAI**, configurado por `base_url` | GitHub Models, OpenAI ou Ollama (`/v1`) |
| Relatório | Jinja2 + HTML estático + Chart.js (ou Observable Plot) | publicado no GitHub Pages |
| Qualidade | ruff (lint e formatação), mypy, pytest | |
| Infra local | Docker Compose | Postgres com pgvector |

**Decisão importante:** como GitHub Models, OpenAI e Ollama expõem APIs compatíveis com OpenAI, existe **um só cliente de LLM** e a troca de provedor é só configuração.

> Confira o catálogo e os limites de uso atuais do GitHub Models antes de fixar os nomes dos modelos. Os limites gratuitos são baixos, e isso molda o desenho do CI (seção 10).

---

## 5. Arquitetura

```
              ┌────────────┐
 data/corpus ─▶  ingest    │ normaliza texto, doc_id, metadados
              └─────┬──────┘
                    ▼
              ┌────────────┐
              │  chunker   │ fixed(size, overlap) | structural(artigo)
              └─────┬──────┘   cada chunk guarda start/end (offsets no doc)
                    ▼
              ┌────────────┐   cache em disco: (modelo, hash do texto) → vetor
              │ embeddings │
              └─────┬──────┘
                    ▼
              ┌────────────┐   uma coleção por IndexConfig
              │  pgvector  │   (chunker, size, overlap, modelo de embedding)
              └─────┬──────┘
 pergunta ─────────▶│ retrieve(top_k)
                    ▼
              ┌────────────┐   cache de respostas: hash(modelo, prompt, params)
              │  generate  │   prompt PT-BR: cite trechos, diga "não sei" se faltar base
              └─────┬──────┘
                    ▼
              ┌────────────┐
              │  evaluate  │ recuperação (determinística) + juiz LLM + abstenção + custo
              └─────┬──────┘
                    ▼
        runs/<run_id>/results.jsonl + summary.json + manifest.json
                    ▼
              ┌────────────┐
              │   report   │ bootstrap, comparação, HTML estático, resumo markdown
              └────────────┘
```

**Ponto-chave de desenho:** top-k **não** exige reindexar. A grade agrupa as configurações por `IndexConfig` e reaproveita o mesmo índice para todos os valores de top-k.

---

## 6. Conjunto de referência (golden set)

Arquivo: `data/golden/cdc.yaml`. O formato marca a evidência **pelo texto, não pelo id do chunk**, porque os ids mudam a cada configuração de chunking.

```yaml
- id: q001
  question: "Comprei um celular pela internet e me arrependi. Posso devolver?"
  category: factual            # factual | multi_trecho | coloquial | nao_respondivel
  answerable: true
  expected_answer: >
    Sim. Em compras fora do estabelecimento comercial, como pela internet,
    o consumidor pode desistir em até 7 dias a contar da assinatura ou do
    recebimento do produto, com devolução dos valores pagos.
  key_points:                  # usados na métrica de cobertura
    - "prazo de 7 dias"
    - "vale para compras fora do estabelecimento comercial"
    - "devolução dos valores pagos"
  evidence:
    - doc: cdc
      quote: "O consumidor pode desistir do contrato, no prazo de 7 dias"
  split: test                  # dev (para ajustar prompts) | test (números publicados)
  reviewed: true               # revisado por humano contra a fonte

- id: q002
  question: "vcs sabem se posso devolver coisa q comprei no site?? me arrependi"
  category: coloquial
  variant_of: q001
  # ... mesma evidência de q001

- id: q040
  question: "Qual o prazo para pedir reembolso de passagem aérea cancelada?"
  category: nao_respondivel    # não está no corpus: o bot deve se abster
  answerable: false
  reviewed: true
```

Regras:
- **Tamanho alvo da v1:** 60 a 80 perguntas, distribuídas mais ou menos assim: 40% factual, 20% multi_trecho (precisa de 2 ou mais trechos), 25% coloquial (variações de perguntas factuais), 15% nao_respondivel.
- `quote` deve ser uma substring do documento. O comando `ragbench golden validate` localiza cada citação (normalizando espaços), grava os offsets e **falha** se não encontrar.
- **Split dev/test:** cerca de 30% das perguntas em `dev`, usadas para ajustar prompts e limiares. Os números do README e do Pages vêm só de `test`. Variações coloquiais ficam no mesmo split da pergunta original.
- O Claude Code pode **rascunhar** perguntas e variações coloquiais, mas a revisão contra a fonte é humana. Só entram na avaliação as perguntas com `reviewed: true`. A credibilidade do projeto depende disso.

---

## 7. Métricas

Todas são calculadas por pergunta e agregadas por configuração e por categoria.

### 7.1 Recuperação (determinística, sem LLM)
Um chunk recuperado **cobre** uma evidência se `sobreposição_em_caracteres / tamanho_da_evidência ≥ 0.5`. O limiar é configurável.

- **Evidence Recall@k:** fração das evidências da pergunta cobertas pelos top-k chunks. É a métrica "o trecho certo estava entre os recuperados?".
- **Hit@k:** 1 se ao menos uma evidência foi coberta.
- **MRR:** posição do primeiro chunk que cobre alguma evidência.
- Perguntas `answerable: false` não entram nessas métricas.

### 7.2 Resposta (LLM como juiz)
O juiz responde **sempre em JSON validado por schema Pydantic**, com `temperature=0`. Se o JSON vier inválido, o sistema tenta de novo até 2 vezes e depois marca `judge_error`, sem quebrar a execução.

- **Fidelidade (faithfulness):** o juiz quebra a resposta em afirmações e marca cada uma como `suportada` ou `não suportada` **pelo contexto recuperado**. Nota = suportadas / total. Mede alucinação.
- **Cobertura:** para cada item de `key_points`, o juiz marca se a resposta o cobre. Nota = cobertos / total. Mede se a resposta atende ao que foi perguntado.
- **Abstenção correta:** se `answerable: false`, vale 1 quando o bot se recusa a responder ou encaminha para um humano. Se `answerable: true`, a recusa conta como **falsa abstenção** e é reportada separadamente.

**O modelo juiz deve ser diferente do modelo gerador**, preferencialmente mais forte, para reduzir o viés de autoavaliação. Os dois vão no manifesto.

### 7.3 Operacionais
- Tokens de entrada e saída, custo estimado (tabela de preços em config) e latência (p50 e p95) por etapa.
- Tamanho do contexto enviado (chunk_size × top_k): explica boa parte do custo.

### 7.4 Nota de qualidade (para ranquear)
`qualidade = média(fidelidade, cobertura, abstenção_correta)`, ponderada pela proporção de cada tipo de pergunta. A fórmula fica explícita no relatório. O relatório **também** mostra a fronteira de Pareto entre qualidade e custo, porque a "melhor" configuração depende do orçamento.

### 7.5 Estatística
- **Bootstrap** sobre as perguntas (1000 reamostragens, semente fixa): intervalo de confiança de 95% para cada métrica.
- **Bootstrap pareado** entre a 1ª e a 2ª colocadas: se o intervalo da diferença incluir zero, o relatório diz **"empate técnico"**, e não "venceu".
- Com cerca de 70 perguntas, diferenças de 2 a 3 pontos geralmente são ruído. O relatório deve deixar isso visível.

---

## 8. Experimento principal

Arquivo `experiments/grid.yaml`:

```yaml
name: cdc-grid-v1
corpus: data/corpus
golden: data/golden/cdc.yaml
embedding: { provider: local, model: intfloat/multilingual-e5-small }
generator: { model: "<modelo-gerador>", temperature: 0 }
judge:     { model: "<modelo-juiz>",    temperature: 0 }
grid:
  chunker: [fixed]           # v1.1: adicionar "structural"
  chunk_size: [500, 1000]    # em caracteres
  overlap: [0, 200]
  top_k: [3, 5]
seed: 42
```

São 8 configurações (2 × 2 × 2). Depois de fechar a v1, adicione `chunker: structural` (um chunk por artigo do CDC). É o experimento que melhor responde "por que esse chunk ganhou?".

**Saídas por execução** em `runs/<timestamp>-<nome>/`:
- `manifest.json`: SHA do git, hash da grade, modelos, versões de bibliotecas, semente e data.
- `results.jsonl`: uma linha por (configuração, pergunta), com chunks recuperados (ids, offsets, scores), resposta, veredito completo do juiz, métricas, tokens e latência.
- `summary.json`: agregados, intervalos de confiança e ranking.

**Requisitos do runner:**
- **Retomável:** se cair no meio (por limite de uso, por exemplo), `ragbench run --resume <run_id>` continua de onde parou.
- Concorrência limitada (semáforo configurável) e backoff exponencial em respostas 429 e 5xx.
- Cache de respostas e de veredictos do juiz em disco (SQLite), com chave pelo hash de (modelo, prompt, parâmetros). Reexecutar uma configuração igual não gasta chamadas.

---

## 9. Relatório

`ragbench report runs/<id>` gera `site/index.html`, estático e sem backend:

1. **Resumo:** configuração vencedora, ou "empate técnico entre X e Y", com as notas principais e intervalos de confiança.
2. **Gráfico principal (vai para o README):** qualidade por configuração com barras de erro.
3. **Pareto qualidade × custo.**
4. **Quebra por categoria:** factual, multi_trecho, coloquial, nao_respondivel. É aqui que costuma aparecer o "porquê".
5. **Divergências:** perguntas em que as duas melhores configurações discordam, lado a lado, com os chunks recuperados destacados. É a evidência para responder "por que esse chunk ganhou?".
6. **Confiabilidade do juiz** (seção 11).
7. **Manifesto:** modelos, versões, commit e data.

Também gera `site/summary.md`, uma versão curta para comentário de PR e para o README.

---

## 10. CI/CD no GitHub

| Workflow | Gatilho | O que faz |
|---|---|---|
| `ci.yml` | push e PR | ruff, mypy, pytest (sem rede, com LLM falso) |
| `eval-smoke.yml` | PR de promoção `development` → `main` | sobe o pgvector como service, roda **15 perguntas fixas do split `dev`** na configuração padrão e **comenta no PR** a diferença em relação à `main` |
| `eval-full.yml` | `workflow_dispatch` em `main` | grade completa no split `test`, com retomada e cache; publica o relatório no **GitHub Pages** (após confirmação) e salva `runs/` como artifact |

- LLM via GitHub Models no Actions: `permissions: models: read` e o `GITHUB_TOKEN`. Para a grade completa, se o limite gratuito não bastar, use um secret opcional com chave de outro provedor (o cliente é o mesmo e só muda `base_url`).
- O cache de LLM (SQLite) é persistido entre execuções com `actions/cache`, para que a grade possa ser concluída ao longo de várias execuções.
- O modelo de embeddings local é cacheado com `actions/cache` (diretório do Hugging Face).

---

## 11. Validação do juiz (quem mede a régua)

Ponto que mais impressiona em entrevista: **provar que o juiz LLM concorda com um humano.**

- `ragbench judge sample --n 40` exporta 40 pares (pergunta, contexto, resposta) aleatórios para `data/human_labels/pending.csv`.
- Você rotula à mão (fidelidade: sim ou não por afirmação, ou nota geral; cobertura por item).
- `ragbench judge agreement` calcula a concordância percentual e o **kappa de Cohen** entre o juiz e o humano, e lista os casos de discordância.
- O resultado entra no relatório e no README, por exemplo "o juiz concorda com a avaliação humana em 88% dos casos (κ = 0,74)".

---

## 12. Estrutura do repositório

```
rag-bench/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── docker-compose.yml
├── .env.example
├── docs/
│   ├── SPEC.md
│   └── adr/
├── data/
│   ├── corpus/            # CDC (+ SOURCES.md)
│   ├── golden/            # cdc.yaml
│   └── human_labels/
├── experiments/
│   └── grid.yaml
├── src/ragbench/
│   ├── config.py          # Settings (pydantic-settings) e modelos de config
│   ├── ingest.py
│   ├── chunking.py        # FixedChunker, StructuralChunker
│   ├── embeddings.py      # LocalE5, OpenAICompatEmbeddings, cache
│   ├── store/
│   │   ├── base.py        # protocolo VectorStore
│   │   ├── pgvector.py
│   │   └── memory.py      # para testes
│   ├── llm.py             # cliente compatível com OpenAI, cache, retry, contagem de tokens
│   ├── prompts/           # templates PT-BR (geração, juiz de fidelidade e de cobertura)
│   ├── generate.py
│   ├── golden.py          # schema, carga e validação de evidências
│   ├── metrics/
│   │   ├── retrieval.py
│   │   ├── judge.py
│   │   └── stats.py       # bootstrap
│   ├── runner.py          # grade, retomada, manifesto
│   ├── report/            # templates Jinja2 + geração do site
│   ├── api.py             # FastAPI
│   └── cli.py             # Typer
├── tests/
├── runs/                  # gitignored
└── .github/workflows/
```

---

## 13. Fases de implementação

Cada fase termina com **testes verdes, lint limpo e os critérios de aceite conferidos**.

### Fase 0: Fundação
- `uv init`, dependências, ruff, mypy, pytest, `.env.example`, `docker-compose.yml` com pgvector, workflow `ci.yml`.
- Script de gates (`uv run gate --tier T0..T4`) e os primeiros guards em `tests/quality/`: tamanho de arquivo (300 linhas), tamanho do `AGENTS.md`, bloqueio de rede em testes unitários.
- `docs/system/` com os documentos listados no `AGENTS.md` (podem começar com um parágrafo cada).
- `Settings` com pydantic-settings: `LLM_BASE_URL`, `LLM_API_KEY`, `GEN_MODEL`, `JUDGE_MODEL`, `EMBED_PROVIDER`, `DATABASE_URL`.
- **Aceite:** `uv run gate --tier T2` passa. `docker compose up -d` sobe o Postgres com a extensão `vector`. O CI fica verde.

### Fase 1: Ingestão e chunking
- Carregar `.md`, `.txt` e `.html` para `Document(doc_id, text, source, metadata)` com texto normalizado.
- `FixedChunker(size, overlap)` em caracteres, tentando quebrar em fronteira de espaço ou pontuação. Cada `Chunk` guarda `doc_id`, `start`, `end` e `text`.
- Salvar o CDC em `data/corpus/` com `SOURCES.md`.
- **Aceite:** teste de propriedade em que os chunks cobrem o documento inteiro e `doc.text[start:end] == chunk.text`. Overlap respeitado. `ragbench ingest --dry-run` imprime estatísticas (número de docs, número de chunks por configuração).

### Fase 2: Embeddings e banco vetorial
- Protocolo `Embedder` com as implementações `LocalE5` (prefixos `query:` e `passage:`) e `OpenAICompatEmbeddings`. Cache SQLite por (modelo, sha256 do texto).
- Protocolo `VectorStore` com `PgVectorStore` (tabela por `IndexConfig`, índice HNSW, similaridade de cosseno) e `MemoryStore`.
- `ragbench index --chunk-size 500 --overlap 0`.
- **Aceite:** indexar duas vezes não recalcula embeddings (verificado pelo cache). Teste de integração com pgvector marcado `@pytest.mark.integration`: uma consulta óbvia retorna o chunk esperado em top-1.

### Fase 3: Recuperação e geração
- `retrieve(query, index_config, top_k)` devolve chunks com score.
- Prompt de geração em PT-BR: responder **só** com base nos trechos, citar `[n]` e responder "Não encontrei essa informação na base" quando faltar base.
- `LLMClient` compatível com OpenAI, com retry e backoff, cache de respostas, contagem de tokens e latência.
- `ragbench ask "pergunta" --chunk-size 1000 --top-k 5` mostra a resposta e os trechos.
- **Aceite:** testes com `FakeLLM`, sem rede. Uma pergunta real sobre o art. 49 responde citando o trecho correto (teste manual registrado no PR).

### Fase 4: Golden set
- Schema Pydantic, carga do YAML, `ragbench golden validate` (localiza as citações, grava offsets, falha com mensagem clara) e `ragbench golden stats` (distribuição por categoria).
- Rascunhar cerca de 70 perguntas. **Revisão humana obrigatória** antes de marcar `reviewed: true`.
- **Aceite:** validate passa e a distribuição por categoria fica próxima da seção 6.

### Fase 5: Métricas
- `metrics/retrieval.py`: Recall@k, Hit@k e MRR por sobreposição de offsets.
- `metrics/judge.py`: juízes de fidelidade e de cobertura com saída JSON validada, detector de abstenção (juiz LLM com resposta booleana) e tratamento de `judge_error`.
- **Aceite:** testes unitários de recuperação com casos construídos à mão (sobreposição parcial, evidência dividida em dois chunks, nenhuma cobertura). Testes do juiz com `FakeLLM` retornando JSON válido, inválido e vazio.

### Fase 6: Runner de experimentos
- Ler `grid.yaml`, expandir as configurações, agrupar por `IndexConfig`, executar com concorrência limitada e gravar `manifest.json`, `results.jsonl` e `summary.json`.
- `--resume` e `--limit N` (subconjunto para smoke).
- **Aceite:** interromper a execução no meio e retomar produz o mesmo resultado de uma execução contínua, sem chamadas duplicadas (verificado pelo cache). Uma execução com `FakeLLM` de ponta a ponta passa no CI.

### Fase 7: Estatística e relatório
- `metrics/stats.py`: bootstrap simples e pareado, com semente fixa.
- `ragbench report <run>` gera `site/index.html` e `site/summary.md` com todos os itens da seção 9.
- **Aceite:** o relatório abre sem servidor (arquivo local). Testes de `stats` com dados sintéticos (diferença conhecida detectada, empate detectado como empate).

### Fase 8: Validação do juiz
- `ragbench judge sample` e `ragbench judge agreement` (concordância e kappa de Cohen), com a seção correspondente no relatório.
- **Aceite:** kappa calculado e conferido com um caso de teste de valor conhecido. Rotular as 40 amostras (tarefa humana).

### Fase 9: API e playground
- FastAPI: `POST /ask` (resposta, chunks e, opcionalmente, avaliação na hora), `GET /runs`, `GET /runs/{id}` e servir `site/` estático.
- Página HTML simples para fazer perguntas, escolher a configuração e ver os trechos e as notas.
- **Aceite:** `uv run uvicorn ragbench.api:app` funciona e os endpoints têm testes com `TestClient`.

### Fase 10: CI de avaliação e Pages
- `eval-smoke.yml` com comentário automático no PR e `eval-full.yml` com deploy no Pages, como na seção 10.
- **Aceite:** um PR de teste recebe o comentário com a tabela de métricas e a diferença para a `main`. O relatório fica acessível na URL do Pages.

### Fase 11: README e resultados
- README em PT-BR (com seção curta em inglês): problema, gráfico principal, achados ("chunk X venceu porque..."), concordância do juiz, como rodar, limitações e próximos passos.
- **Aceite:** alguém clona o repositório e roda `docker compose up -d && uv run ragbench run experiments/grid.yaml --limit 10` seguindo só o README.

---

## 14. CLAUDE.md

As regras do projeto vivem no `AGENTS.md`. O Claude Code lê o `CLAUDE.md`, que só importa o `AGENTS.md`:

```markdown
@AGENTS.md
```

---

## 15. Próximos passos (v2, ligados ao mercado)

- **GitHub Action reutilizável** (`uses: <usuario>/rag-bench-action@v1`) para qualquer projeto de chatbot avaliar a si mesmo em cada PR.
- **Gerador de variações coloquiais**: a partir de perguntas revisadas, gerar versões no estilo WhatsApp (abreviação, erro de digitação, áudio transcrito) para revisão humana.
- **Novas dimensões da grade:** busca híbrida (BM25 com vetor), reranker e comparação de modelos geradores por **custo por resposta correta**.
- **Relatório para cliente final:** versão em PDF, sem jargão, para agências entregarem junto com o bot.
- **Dogfooding:** rodar o rag-bench no seu RAG em produção e documentar as regressões encontradas.
