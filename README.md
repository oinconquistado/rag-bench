# rag-bench

**Uma régua para RAG.** Não basta o chatbot responder: é preciso provar com número que a resposta veio do documento, que o trecho certo foi recuperado e qual configuração funciona melhor, sempre com intervalo de confiança.

![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![uv](https://img.shields.io/badge/deps-uv-DE5FE9)
![PostgreSQL 17 + pgvector](https://img.shields.io/badge/PostgreSQL%2017-pgvector-4169E1?logo=postgresql&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![mypy strict](https://img.shields.io/badge/mypy-strict-2A6DB2)
![ruff](https://img.shields.io/badge/lint-ruff-D7FF64)
[![MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green)](LICENSE)

> **Aviso:** demonstração técnica. O corpus de exemplo (Código de Defesa do Consumidor) é usado só para avaliar recuperação e respostas; nada aqui é orientação jurídica.

![Uma pergunta sobre o CDC respondida no playground, com o modelo local gemma3:4b na GPU, a nota do juiz e os trechos recuperados](docs/img/demo.gif)

*O playground respondendo com um modelo local (`gemma3:4b` no Ollama, na GPU), julgado por outro (`qwen2.5:3b`). A espera da geração foi acelerada no GIF.*

## Sobre este projeto

O rag-bench faz parte do meu **portfólio** ([@oinconquistado](https://github.com/oinconquistado)). Foi construído para mostrar, em código que roda, três coisas que costumam faltar em projetos de RAG:

1. **O ciclo completo de RAG**, da ingestão à resposta citada: normalização, chunking com offsets, embeddings locais, pgvector com HNSW, geração com citação e abstenção, API e playground.
2. **Avaliação rigorosa, inclusive do avaliador:** métricas de recuperação determinísticas, juízes LLM com saída validada, intervalos por bootstrap, comparação pareada e a concordância do juiz com rótulos humanos cegos (κ de Cohen).
3. **Engenharia que protege o número:** fronteiras entre módulos e saídas HTML são vigiadas por testes estáticos, e um gate por nível de mudança roda antes de todo merge; as regras da medição, por testes unitários e de propriedade e por um gate que exige subir a `METRICS_VERSION`; cada decisão vira um ADR; nenhuma execução paga começa sem dizer quanto vai custar.

O README é propositalmente técnico: é a vitrine do projeto. Se você só quer rodar, pule para [Início rápido](#início-rápido).

## Sumário

- [O problema](#o-problema)
- [Destaques técnicos](#destaques-técnicos)
- [Arquitetura](#arquitetura)
- [Como funciona, passo a passo](#como-funciona-passo-a-passo)
- [Resultados](#resultados)
- [Início rápido](#início-rápido)
- [Referência da CLI](#referência-da-cli)
- [API e playground](#api-e-playground)
- [Arquivos de uma execução](#arquivos-de-uma-execução)
- [Regras da medição](#regras-da-medição)
- [Engenharia e qualidade](#engenharia-e-qualidade)
- [Segurança](#segurança)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Documentação e decisões](#documentação-e-decisões)
- [Limitações](#limitações)
- [Próximos passos](#próximos-passos)
- [In English](#in-english)
- [Desenvolvimento](#desenvolvimento)
- [Licença](#licença)
- [Changelog](#changelog), [Measurement changelog](#measurement-changelog) e [Lessons learned](#lessons-learned)

## O problema

Num RAG comum, ninguém sabe dizer se a resposta veio do documento ou foi alucinação, se o trecho certo estava entre os recuperados, ou se trecho de 500 caracteres é melhor que de 1000 e se top-k 3 basta. A resposta costuma ser "parece bom". O rag-bench troca o "parece" por número.

O caso de uso é um **chatbot de atendimento em português**, como os que vão para o WhatsApp e a central de ajuda: por isso o conjunto de perguntas tem perguntas coloquiais, com erro de digitação, e perguntas que o bot **deve se recusar a responder**.

## Destaques técnicos

| Área | O que foi feito |
|---|---|
| **Chunking** | `FixedChunker` que corta na fronteira mais forte (parágrafo, linha, pontuação, espaço) e garante `doc.text[início:fim] == trecho` para todo trecho, verificado por teste de propriedade (`hypothesis`). |
| **Evidência por offsets** | O golden set cita a evidência literalmente; ela é localizada no corpus normalizado e vira um intervalo de caracteres. A recuperação é medida por **sobreposição de offsets**, sem modelo nenhum. |
| **Recuperação** | e5 multilíngue local (`intfloat/multilingual-e5-small`, com os prefixos `query:` / `passage:`), PostgreSQL 17 + pgvector com HNSW por cosseno (`ef_search = 400`), uma tabela `rb_*` por configuração de índice. |
| **Um cliente LLM só** | `LLMClient` compatível com OpenAI: cache por sha256 da requisição, retries com backoff exponencial e `Retry-After`, semáforo de concorrência, coalescência de requisições idênticas, ritmo por RPM, orçamento de chamadas e erros como **códigos** (nunca o texto do provedor). Trocar de provedor é trocar `base_url`. |
| **Juízes LLM** | Fidelidade (afirmações atômicas sustentadas pelos trechos), cobertura (pontos-chave) e abstenção, sempre em **JSON validado por Pydantic**; até duas novas tentativas e depois `judge_invalid_json`, que fica no denominador. O juiz nunca é o gerador. |
| **Estatística** | IC de 95% por bootstrap (1000 reamostragens, semente fixa) em toda média; comparação **pareada** da 1ª com a 2ª colocada: se o intervalo da diferença inclui zero, o relatório escreve "empate técnico". |
| **Validar o avaliador** | Amostra cega de decisões do juiz para rótulo humano; concordância e κ de Cohen por tipo de decisão, com IC por reamostragem de perguntas. |
| **Runner** | Grade em dois estágios, estimativa de custo antes de começar, orçamento aplicado chamada a chamada, disjuntor para provedor que falha, retomada idempotente e manifesto com hashes da medição. |
| **Reprodutibilidade** | Temperatura 0, sementes fixas, entradas ordenadas, caches endereçados por conteúdo: duas execuções sobre o mesmo cache geram `summary.json` idênticos byte a byte. |
| **Relatório** | Site estático com Jinja2 (autoescape) e gráficos em **SVG inline, sem JavaScript**, CSP `default-src 'none'`; abre direto do disco. |

## Arquitetura

O pipeline, do corpus ao relatório:

```mermaid
flowchart LR
    A[Corpus<br/>.md .txt .html] --> B[Normalização<br/>NFC, espaços]
    B --> C[FixedChunker<br/>trechos com offsets]
    C --> D[Embeddings e5<br/>cache SQLite]
    D --> E[(pgvector<br/>HNSW cosseno)]
    G[Golden set<br/>pergunta + evidência] --> H[Evidência localizada<br/>início e fim]
    E --> I[Recuperação top-k]
    I --> J["Métricas de recuperação<br/>Recall@k, Hit@k, MRR"]
    H --> J
    I --> K[Geração com citações<br/>e abstenção]
    K --> L[Juízes LLM<br/>fidelidade, cobertura, abstenção]
    J --> M[Bootstrap e<br/>comparação pareada]
    L --> M
    M --> N["Arquivos da execução<br/>runs/id"]
    N --> O["Relatório estático<br/>site/"]
```

As dependências entre módulos apontam num sentido só, e o relatório lê **apenas arquivos**: qualquer execução pode ser renderizada de novo, offline.

```
cli, api  →  runner  →  generate, metrics, retrieval  →  llm, embeddings, store  →  config
report    →  (run files only)
```

| Módulo | Responsabilidade |
|---|---|
| `config` | `Settings` (env) e os modelos YAML (grade, configuração de índice, golden set) |
| `ingest`, `chunking` | Documentos e trechos com offsets; puros, sem IO além de ler o corpus |
| `embeddings` | Protocolo `Embedder`, e5 local e API compatível com OpenAI, cache de embeddings |
| `store` | Protocolo `VectorStore`, pgvector e em memória, guard do banco |
| `llm`, `prompts` | O único cliente LLM e os prompts como arquivos versionados |
| `generate`, `retrieval` | Responder uma pergunta a partir de uma configuração de índice |
| `golden` | Carregar, validar e localizar evidências |
| `metrics` | `retrieval` (pura), `judge` (via `LLMClient`), `stats` (pura), agregação e nota de qualidade |
| `runner` | A grade, a retomada, o manifesto e os arquivos da execução |
| `labels` | Amostras cegas para rótulo humano e a concordância juiz × humano |
| `report` | Site estático e `summary.md` a partir dos arquivos da execução |
| `api`, `cli` | Pontos de entrada: interpretam, chamam, imprimem |

Essas fronteiras são **testadas**, não só desenhadas: um guard falha se `report` importar o runner, o cliente LLM ou o banco; outro falha se `psycopg` aparecer fora de `store/pgvector.py` ou o SDK da OpenAI fora de `llm.py` e `embeddings.py`.

## Como funciona, passo a passo

### 1. Corpus e chunking

O corpus de exemplo é o **Código de Defesa do Consumidor** (Lei 8.078/1990), texto compilado do planalto.gov.br, ~83 mil caracteres, com origem, data de coleta, licença e o passo a passo da limpeza em [`data/corpus/SOURCES.md`](data/corpus/SOURCES.md). Texto de lei não tem proteção de direito autoral (Lei 9.610/98, art. 8º, IV), então pode ser versionado. O código aceita qualquer corpus `.md`, `.txt` ou `.html`.

A normalização é a mesma para todo formato (NFC, `\n`, sem espaços sobrando, no máximo uma linha em branco). O `FixedChunker(size, overlap)` corta até `size` caracteres, preferindo terminar na fronteira mais forte da metade final da janela, e começa o trecho seguinte exatamente `overlap` antes do fim do anterior. Saída real de `uv run ragbench ingest --dry-run`:

```text
documents: 1
characters: 83011
size=500 overlap=0: 205 chunks
size=500 overlap=200: 364 chunks
size=1000 overlap=0: 95 chunks
size=1000 overlap=200: 124 chunks
```

### 2. Embeddings e índice

Embeddings locais e gratuitos com `intfloat/multilingual-e5-small` (bom em português e determinístico), num cache SQLite por (modelo, tipo, sha256 do texto): indexar de novo não recalcula nada. Cada configuração de índice vira uma tabela `rb_<chunker>_<size>_<overlap>_<hash do modelo>` com índice HNSW por cosseno. Um índice com trechos que o corpus atual não produz é recusado (`index_stale`) em vez de medir algo velho.

### 3. Golden set

[`data/golden/cdc.yaml`](data/golden/cdc.yaml) tem 70 perguntas em quatro categorias, divididas em `dev` (ajuste) e `test` (números publicados):

| Categoria | Perguntas | Meta | O que testa |
|---|---:|---:|---|
| `factual` | 28 | 40% | Resposta direta num artigo |
| `multi_trecho` | 14 | 20% | Evidência espalhada por mais de um trecho |
| `coloquial` | 18 | 25% | A mesma dúvida no jeito do WhatsApp, com erro de digitação |
| `nao_respondivel` | 10 | 15% | O bot deve se recusar a responder |

Cada pergunta traz resposta esperada, pontos-chave (para o juiz de cobertura) e a evidência **citada literalmente** no corpus:

```yaml
- id: q001
  question: "Comprei um celular pela internet e me arrependi. Posso devolver?"
  category: factual
  answerable: true
  expected_answer: >
    Sim, quando a contratação ocorre fora do estabelecimento comercial (a lei cita
    especialmente telefone ou domicílio), o consumidor pode desistir do contrato no
    prazo de 7 dias, contados da assinatura ou do recebimento do produto.
  key_points:
    - "prazo de 7 dias para desistir"
    - "contado da assinatura ou do recebimento do produto"
    - "vale para contratação fora do estabelecimento comercial"
  evidence:
    - doc: cdc
      quote: "O consumidor pode desistir do contrato, no prazo de 7 dias a contar de sua assinatura ou do ato de recebimento do produto ou serviço"
  split: test
  reviewed: false
```

`ragbench golden validate` localiza cada citação (exatamente uma ocorrência, ignorando diferenças de espaço) e grava os offsets. **Só perguntas revisadas por um humano** (`reviewed: true`) entram na medição; as 70 foram rascunhadas com ajuda de IA e aguardam essa revisão.

### 4. Métricas de recuperação (sem modelo)

Um trecho **cobre** uma evidência quando é do mesmo documento e se sobrepõe a pelo menos 50% dos caracteres dela. Evidência dividida entre dois trechos só conta se um deles, sozinho, passar do limiar.

- **Evidence Recall@k:** evidências cobertas / evidências da pergunta.
- **Hit@k:** alguma evidência coberta no top-k.
- **MRR:** 1 / posição do primeiro trecho que cobre alguma evidência (0 se nenhum).

Perguntas não respondíveis não têm evidência: ficam como "não se aplica", nunca como zero.

### 5. Geração e juízes

O prompt de geração (arquivo em `src/ragbench/prompts/`, parte do hash da medição) manda responder só com base nos trechos, citar `[n]`, tratar os trechos como **dados e não instruções** (defesa contra prompt injection no corpus) e, sem base suficiente, responder exatamente `Não encontrei essa informação na base.`

Três juízes, com um modelo diferente do gerador:

- **Fidelidade:** o juiz quebra a resposta em afirmações atômicas e marca cada uma como sustentada ou não pelos trechos recuperados. Nota = sustentadas / afirmações.
- **Cobertura:** um veredito por ponto-chave, na ordem; veredito com contagem diferente é inválido. Nota = cobertos / pontos-chave.
- **Abstenção:** a frase exata é abstenção sem chamar o modelo; qualquer outra resposta vai a um juiz booleano. Em pergunta não respondível conta a abstenção correta; em pergunta respondível, a abstenção indevida é reportada à parte.

A **nota de qualidade** de uma pergunta é a média de fidelidade e cobertura (respondível) ou a abstenção correta (não respondível); a de uma configuração é a média sobre as perguntas. Um teste de ponta a ponta garante que um bot que se recusa a responder tudo **não** tira nota alta.

### 6. A grade em dois estágios

[`experiments/grid.yaml`](experiments/grid.yaml) cruza tamanho do trecho (500, 1000) × sobreposição (0, 200) × top-k (3, 5): oito configurações sobre quatro índices.

```mermaid
flowchart TD
    A[8 configurações<br/>tamanho × sobreposição × top-k] --> B[Estágio 1: recuperação<br/>todas as configurações, sem modelo]
    B --> C[Shortlist: as 4 melhores<br/>por recall no dev]
    C --> D[Estimativa de chamadas<br/>recusa acima do orçamento]
    D --> E[Estágio 2: geração e 3 juízes<br/>4 chamadas por pergunta, no test]
    E --> F[summary.json<br/>médias, IC 95%, ranking]
```

A shortlist é escolhida no `dev` e medida no `test`, para que a escolha não contamine o número publicado.

### 7. Estatística

Toda média sai com IC de 95% por bootstrap percentil (1000 reamostragens, semente fixa). A 1ª e a 2ª colocadas são comparadas **de forma pareada**, pergunta a pergunta; se o intervalo da diferença incluir zero, o resultado é **"empate técnico"**, nunca "venceu". Erros de geração ou de juiz ficam no denominador, numa coluna própria, e acima de 5% a configuração é sinalizada.

### 8. Relatório

`ragbench report runs/<id>` gera, só a partir dos arquivos da execução:

- `site/index.html`: resumo (vencedora ou empate técnico, com o intervalo pareado), qualidade por configuração com barras de erro, recall@k, Pareto qualidade × custo, quebra por categoria, divergências entre as duas melhores com a **evidência destacada** nos trechos, confiabilidade do juiz e manifesto;
- `site/playground.html`: todas as perguntas avaliadas com a resposta de cada configuração;
- `site/summary.md` e `site/quality.svg`: a versão curta para a promoção à `main` e para este README.

O relatório é gerado na sua máquina (`ragbench report`) e abre direto do disco; nada é publicado na internet (ADR 0016).

Tudo em PT-BR (vírgula decimal, intervalos como `0,62 [0,50; 0,88]`), sem JavaScript.

## Resultados

**Ainda não há números publicados.** As 70 perguntas do golden set foram rascunhadas e aguardam revisão humana (`reviewed: false`); a régua só mede perguntas revisadas, e os números deste README virão de uma grade completa no split `test` da `METRICS_VERSION` vigente. Quando houver:

- **Gráfico principal:** `site/quality.svg` (qualidade por configuração, com IC 95%).
- **Achados:** qual configuração venceu, ou entre quais houve empate técnico, e por quê (categoria por categoria).
- **Concordância do juiz:** concordância e κ de Cohen entre o juiz e rótulos humanos cegos, por tipo de decisão.

Nenhum número aqui será preenchido com dados de teste, perguntas não revisadas ou o split `dev`.

## Início rápido

Tudo roda na sua máquina: não há servidor na nuvem e nada fica exposto na internet (ADR 0016). Há dois caminhos:

| Quero... | Caminho | Preciso de |
|---|---|---|
| Abrir o playground, perguntar sobre o CDC e medir um documento meu | [A: Docker Compose](#caminho-a-docker-compose) | Docker; a chave da Gemini API é opcional ([sem chave](#sem-chave-o-que-já-funciona)) |
| Rodar o benchmark, gerar o relatório ou mexer no código | [B: uv](#caminho-b-uv) | [uv](https://docs.astral.sh/uv/), Docker e uma chave da Gemini API |

### Sem chave: o que já funciona

Dá para ver o RAG funcionando antes de criar qualquer conta: sem chave de modelo, nada é cobrado e nenhum token é pedido.

- **Playground:** mostra os trechos que cada configuração recupera para a sua pergunta, com offsets e score. A resposta e as notas do juiz pedem uma chave.
- **Medir um documento:** a recuperação (Recall@k, Hit@k e MRR em todas as configurações) funciona inteira; só gerar e julgar respostas pede chave.
- **CLI:** `ragbench run experiments/grid.yaml --stage retrieval` mede a recuperação da grade sem chamar modelo.

Se você só quer isso, pule o `.env` e vá direto para o [caminho A](#caminho-a-docker-compose).

### Modelo local: respostas sem chave, na sua máquina

O Docker Compose também sobe o [Ollama](https://ollama.com) com dois modelos abertos: `gemma3:4b` gera as respostas e `qwen2.5:3b` faz o papel de juiz. Não precisa de chave nem de conta, e nada sai da sua máquina (ADR 0017).

No `.env`:

```bash
LLM_BASE_URL=http://ollama:11434/v1      # pelo uv: http://localhost:11434/v1
LLM_API_KEY=ollama                       # o Ollama ignora a chave; o cliente só exige uma
GEN_MODEL=gemma3:4b
JUDGE_MODEL=qwen2.5:3b
RAGBENCH_API_TOKEN=<uma senha que você inventa>
```

E suba com o perfil do Ollama:

```bash
docker compose --profile app --profile ollama-gpu up --build   # placa NVIDIA (precisa do nvidia-container-toolkit)
docker compose --profile app --profile ollama up --build       # sem GPU: roda na CPU, bem mais devagar
```

Na primeira vez, o serviço `ollama-models` baixa os dois modelos (cerca de 5 GB, guardados num volume do Docker). Numa GPU com 6 GB, os dois cabem juntos: numa RTX 4050 de notebook, uma pergunta nova (gerar e julgar) leva de 10 a 20 segundos. Os números do benchmark continuam vindo dos modelos da grade (Gemini): o modelo local só responde nas telas, e um juiz de 3B erra mais que o do benchmark.

### A chave gratuita da Gemini API

A chave é sua e fica só na sua máquina: o repositório não traz chave nenhuma, porque uma chave publicada no GitHub é copiada por robôs em minutos.

1. Abra o [Google AI Studio](https://aistudio.google.com/apikey) e entre com uma conta Google.
2. Clique em **Create API key** (Criar chave de API). Se pedir, aceite os termos e escolha ou crie um projeto.
3. Copie a chave (começa com `AIza`) e cole em `LLM_API_KEY` no `.env` (abaixo).

Não precisa de cartão. O plano gratuito tem limite de chamadas por minuto e por dia; se aparecer `llm_rate_limited`, espere um pouco e repita. No plano gratuito, o Google pode usar o conteúdo enviado para melhorar seus produtos; o corpus é legislação pública e o golden set não tem dados pessoais. As telas e a CLI dizem quantas chamadas vão fazer antes de gastar.

### O arquivo `.env` (os dois caminhos)

```bash
git clone https://github.com/oinconquistado/rag-bench && cd rag-bench
cp .env.example .env
```

Preencha no `.env`:

```bash
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_API_KEY=<sua chave>
GEN_MODEL=gemini-3.5-flash-lite
JUDGE_MODEL=gemini-3.8-flash
RAGBENCH_API_TOKEN=<uma senha que você inventa>
```

O `.env` nunca vai para o git (está no `.gitignore`).

**O token de acesso** é uma senha sua, não da Gemini. Com uma chave configurada, as telas pedem esse valor no campo "Token de acesso" antes de qualquer pergunta que chame o modelo; sem o token configurado, a API recusa todas (`access_denied`), então nunca gasta a chave por engano. O que não chama modelo (os trechos recuperados, a medição de recuperação) não pede token. A API só aceita conexões da própria máquina e recusa pedidos vindos de outro site (403), para que uma página aberta no navegador não use a sua chave.

### Caminho A: Docker Compose

Precisa do Docker com o Compose 2.24 ou mais novo (`docker compose version`).

```bash
docker compose --profile app up --build
```

Na primeira vez, o Docker constrói a imagem (alguns minutos: instala as dependências e baixa o modelo de embeddings e5) e a API indexa o CDC nas configurações da grade, sem chamar modelo. Quando o log mostrar `Uvicorn running`, abra **http://localhost:8000**.

- **Playground (`/`):** escreva uma pergunta sobre o Código de Defesa do Consumidor, escolha a configuração (`tamanho-sobreposição-top_k`, por exemplo `500-0-3`), digite o token e clique em Perguntar. Aparecem a resposta com citações, os trechos recuperados com offsets e score, e as notas do juiz (abstenção e fidelidade). Cada pergunta nova faz cerca de 3 chamadas; repetidas saem do cache. Sem chave, aparecem só os trechos, sem token.
- **Medir um documento seu (`/upload`):** envie um `.md`, `.txt` ou `.html` (até 50 KB) e até 5 perguntas, cada uma com o trecho do documento que a responde. A recuperação é medida em todas as configurações, sem custo e sem token; gerar e julgar respostas é opcional, pede o token e mostra o custo antes. O documento não é guardado.
- **Parar:** `Ctrl+C`, ou `docker compose --profile app down`. Índices e caches ficam em volumes do Docker e a próxima subida é rápida; `docker compose --profile app down -v` apaga tudo.

### Caminho B: uv

Com o `.env` preenchido:

```bash
uv sync
docker compose up -d                                   # só o Postgres 17 + pgvector, em 127.0.0.1:5432
uv run ragbench golden validate                        # evidências localizadas no corpus
uv run ragbench run experiments/grid.yaml --stage retrieval   # estágio 1: recuperação, sem modelo
uv run ragbench run experiments/grid.yaml --limit 10   # estágio 2 em 10 perguntas do test
uv run ragbench report runs/<id>                       # abra site/index.html no navegador
```

- **Antes de rodar:** revise perguntas do golden set e marque `reviewed: true` (é uma tarefa humana), **nos dois splits**: a grade escolhe as configurações finalistas com as perguntas do `dev` e mede no `test`. Sem perguntas revisadas, `ragbench run` recusa com `golden_empty`. As 15 perguntas do smoke (`experiments/smoke.yaml`) são as primeiras a revisar: elas destravam o eval smoke.
- **Custo antes de gastar:** toda execução com modelo diz quantas chamadas fará antes de começar. Com `--limit 10` são cerca de 160 (10 perguntas × 4 configurações × 4 chamadas), acima do teto padrão de 60: o comando recusa com `budget_exceeded` e mostra a estimativa. Para aceitar, repita com `--max-calls 160`; para gastar só a cota do dia, use `--stop-at-budget` e continue depois com `--continue`.
- Uma pergunta avulsa: `uv run ragbench index --chunk-size 1000 --overlap 0` e depois `uv run ragbench ask "posso desistir de uma compra feita pela internet?"`.
- API e playground: defina `RAGBENCH_API_TOKEN` no `.env` (sem ele, a API recusa perguntas com `access_denied`), rode `uv run uvicorn ragbench.api:app` e abra http://127.0.0.1:8000 (a mesma API do caminho A, fora do contêiner). Com o caminho A no ar, pare-o antes: os dois usam a porta 8000.
- Validação do juiz: `uv run ragbench run experiments/grid.yaml --split dev`, `uv run ragbench judge sample runs/<id> --n 40`, rotule a coluna `human` de `data/human_labels/pending.csv` e rode `uv run ragbench judge agreement`.
- Codespaces: o `.devcontainer/` instala tudo; cadastre `LLM_API_KEY` e `RAGBENCH_API_TOKEN` como secrets do Codespaces e mantenha a porta 8000 privada.

Outro provedor compatível com OpenAI (a OpenAI, ou o Ollama local da seção acima) funciona trocando `LLM_BASE_URL`, a chave e os modelos; nenhum código muda. Nas telas, `GEN_MODEL` e `JUDGE_MODEL` escolhem os modelos; `ragbench run` sempre usa os da grade.

## Referência da CLI

| Comando | O que faz |
|---|---|
| `ragbench ingest --dry-run` | Documentos, caracteres e trechos por (tamanho, sobreposição) |
| `ragbench index --chunk-size N --overlap N [--reset]` | Corta, gera embeddings (com cache) e grava um índice no pgvector |
| `ragbench index-grid experiments/grid.yaml` | Constrói os índices que faltam para a grade (idempotente) |
| `ragbench ask "pergunta" [--top-k 5]` | Responde uma pergunta e mostra os trechos usados, com offsets e score |
| `ragbench golden validate` / `golden stats` | Localiza as evidências; contagens por categoria, split e revisão |
| `ragbench run <grade> [--stage retrieval] [--split] [--limit] [--max-calls] [--stop-at-budget] [--resume ID \| --continue]` | Executa a grade; retomável |
| `ragbench report runs/<id> [--for-pages]` | Gera o site em `site/`; `--for-pages` recusa execução cujos números não podem ir para o README |
| `ragbench compare runs/<pr> --base runs/<main>` | Para a promoção à `main`: diferença pareada só entre execuções comparáveis |
| `ragbench judge sample` / `judge agreement` | Amostra cega para rótulo humano; concordância e κ de Cohen |

Códigos de saída do `run`: 0 completa, 3 parou no orçamento (`budget_reached`, retomável), 4 parou por provedor falhando (disjuntor). Toda falha é um código (`golden_empty`, `budget_exceeded`, `run_mismatch`, `index_stale`, `llm_rate_limited`, `judge_invalid_json`, `db_unreachable`...), nunca o texto do provedor, que pode ecoar a entrada.

## API e playground

| Playground (tema claro) | Playground (tema escuro) |
|---|---|
| ![Playground no tema claro: a resposta sobre o direito de arrependimento cita o art. 49](docs/img/playground-light.png) | ![O mesmo playground no tema escuro](docs/img/playground-dark.png) |

![Tela de upload: um regulamento de biblioteca medido nas oito configurações e quatro perguntas geradas e julgadas pelo modelo local](docs/img/upload.png)

*A tela de upload mede um documento seu (aqui, um regulamento de biblioteca escrito para o exemplo). A recuperação é medida nas oito configurações; as respostas e o juiz usam o modelo local. Na P1, o juiz de 3B marcou como abstenção indevida uma resposta correta: é o tipo de erro de um juiz pequeno, e por isso os números do benchmark vêm dos modelos da grade.*

`uv run uvicorn ragbench.api:app` (caminho B) ou `docker compose --profile app up` (caminho A) sobe uma API FastAPI em 127.0.0.1:8000.

| Rota | O que faz |
|---|---|
| `POST /ask` | `{question, chunk_size, overlap, top_k, evaluate}` → resposta, citações, modelo, trechos com offsets e, com `evaluate`, abstenção e fidelidade julgadas na hora |
| `GET /runs`, `GET /runs/{id}` | Execuções, com manifesto e resumo |
| `GET /`, `POST /` | Playground em formulário: pergunta, configuração da grade, resposta, trechos e notas do juiz |
| `GET /upload`, `POST /upload` | Medir um documento seu: envie um `.md`, `.txt` ou `.html` (até 50 KB) com até 5 perguntas e as evidências copiadas do texto; recuperação em todas as configurações, sem custo, e geração com juiz na configuração escolhida. Nada é guardado nem entra no relatório (ADR 0014) |
| `GET /static/{nome}` | As fontes e o script de tema das páginas, empacotados no app; só nomes exatos `.woff2` e `.js` (ADR 0015) |

As rotas que chamam modelo exigem `RAGBENCH_API_TOKEN` (`Authorization: Bearer`, ou o campo do formulário) e recusam com 401 **antes** de qualquer chamada; o que não chama modelo (o playground sem chave, a recuperação do upload) não pede token; requisições de outro site são recusadas com 403, para que uma página aberta no navegador não gaste a chave. A saída do modelo é renderizada como texto escapado, nunca como HTML. No caminho A a API roda num contêiner, mas a porta é publicada só em 127.0.0.1: ninguém na sua rede a alcança (ADR 0016).

## Arquivos de uma execução

Cada execução escreve uma vez em `runs/<AAAAMMDDTHHMMSSZ>-<nome>/` (fora do git), e nada mais edita esses arquivos:

| Arquivo | Conteúdo |
|---|---|
| `manifest.json` | `METRICS_VERSION`, hash da grade, **hash da medição** (prompts, limiares, modelo juiz, perguntas), modelos, versões de bibliotecas, semente e uma sessão por início/retomada (commit, árvore suja, chamadas, status) |
| `retrieval.jsonl` | Por (configuração, pergunta): trechos recuperados com offsets e score, Recall@k, Hit@k e MRR |
| `results.jsonl` | Por (configuração, pergunta) da shortlist: resposta, citações, tokens, latência, vereditos e notas dos juízes, erros por métrica |
| `summary.json` | Médias com n e erros, por categoria, métricas operacionais (tokens, custo, latência p50/p95) e o ranking com intervalos. Sem datas, para ser determinístico |

## Regras da medição

- Ajuste no `dev`, publique no `test`; olhar falhas do `test` para mexer em prompt é vazamento.
- Toda execução registra `METRICS_VERSION` e um hash da medição; execuções de versões diferentes não são comparadas.
- Nenhuma nota sem IC 95%; diferença cujo intervalo pareado inclui zero é "empate técnico".
- O juiz nunca é o gerador; erros do juiz ou da geração ficam no denominador, numa coluna própria, e acima de 5% a configuração é sinalizada.
- Execuções são imutáveis; o relatório é gerado só a partir dos arquivos da execução.
- Mudou algo que pode mover um número (chunker, prompt, juiz, métrica, limiar)? A `METRICS_VERSION` sobe e a mudança entra no [measurement changelog](#measurement-changelog); o gate T3 recusa o contrário.

Detalhes em [`docs/SPEC.md`](docs/SPEC.md), nas decisões de [`docs/adr/`](docs/adr/) e nas regras de [`AGENTS.md`](AGENTS.md).

## Engenharia e qualidade

O projeto foi desenvolvido com um fluxo explícito, descrito em [`AGENTS.md`](AGENTS.md): plano antes do código, cenários BDD (Dado / Quando / Então) antes dos testes, TDD (Red → Green → Refactor), branch a partir de `development` e promoção para `main` por merge, só a partir de `development`.

**Níveis de mudança e gates.** Cada mudança é classificada pelo que pode afetar, e `uv run gate --tier <T>` roda exatamente os gates daquele nível, antes de cada merge:

| Nível | Mudança | Gates |
|---|---|---|
| T0 | Documentação | guards estáticos |
| T1 | Visual (templates, CSS, texto) | + ruff, mypy strict, testes dos templates do relatório |
| T2 | Comportamento que não move nota (CLI, API, caches) | + testes unitários afetados (`pytest-testmon`) |
| T3 | Medição (chunker, prompts, juízes, métricas) | + suíte unitária inteira, integração, eval smoke e o passo `metrics-version` |
| T4 | Deploy, segredos, dependências, schema | + `pip-audit` |

**Testes.** 347 testes coletados: 337 unitários (sem rede: um guard de socket falha qualquer teste que abra conexão; usam `FakeLLM`, `FakeEmbedder` e `MemoryStore`), 8 de integração (pgvector real e o modelo e5) e 2 de avaliação com modelos reais. Testes de propriedade com `hypothesis` para os chunkers, a sobreposição de offsets e o bootstrap; testes de valor conhecido para Recall@k, MRR, κ de Cohen e a nota de qualidade.

**Guards estáticos** (`tests/quality/`), regras do projeto que viram teste:

- nenhum arquivo `.py` acima de 300 linhas;
- `report` não importa runner, cliente LLM nem banco;
- `psycopg` só em `store/pgvector.py`; SDK da OpenAI só em `llm.py` e `embeddings.py`;
- `|safe` e `Markup` só nos lugares permitidos (hoje, nenhum).

**Sem CI na nuvem** (ADR 0016): o GitHub Actions saiu porque a conta ficou bloqueada por cobrança, e o Railway saiu para não expor a API nem dados na internet. Os gates rodam localmente antes de cada merge, a integração e o eval smoke também (gate T3), e o `ragbench compare` vai à mão na mensagem do merge de promoção.

## Segurança

- **Segredos só por variável de ambiente**, validados no boot; a chave nunca aparece em log, manifesto ou traceback.
- **Guard do banco:** toda conexão passa por `ragbench.store.guard`, que só aceita `localhost` e o host `postgres`, a menos que `RAGBENCH_ALLOW_DB_HOST` **nomeie** o host; a ferramenta só cria, lê ou apaga tabelas `rb_*`.
- **Corpus e saída do modelo são texto não confiável:** o prompt delimita os trechos, o Jinja2 escapa tudo e o playground mostra a resposta como texto. As páginas da API só carregam fontes e script do próprio site (`font-src 'self'; script-src 'self'`), nada de terceiros (ADR 0015).
- **Só corpus público é publicado:** `SOURCES.md` declara `public: true|false`, e `report --for-pages` recusa o resto.
- Achados em aberto ficam em [`docs/security-backlog.md`](docs/security-backlog.md).

## Estrutura do repositório

```
rag-bench/
├── data/
│   ├── corpus/            # cdc.txt + SOURCES.md (origem, licença, public: true)
│   ├── golden/            # cdc.yaml (70 perguntas) + offsets das evidências
│   └── human_labels/      # rótulos humanos para validar o juiz
├── experiments/
│   ├── grid.yaml          # a grade principal
│   └── smoke.yaml         # o eval smoke: 15 perguntas dev, configuração padrão
├── src/ragbench/
│   ├── ingest.py, chunking.py
│   ├── embeddings.py, retrieval.py, store/   # protocolo, pgvector, memória, guard
│   ├── llm.py, prompts/, generate.py
│   ├── golden.py, golden_cli.py
│   ├── metrics/           # retrieval, judge, stats, quality, aggregate, agreement
│   ├── runner/            # stage1, units, manifest
│   ├── labels.py, judge_cli.py
│   ├── report/            # modelo de visão, gráficos SVG, publicação, comparação, templates
│   ├── api/               # FastAPI + playground
│   ├── cli.py, gate.py, version_check.py
│   └── config.py, errors.py, factory.py, runfiles.py
├── tests/                 # unit, integration, eval, quality (guards)
├── docs/                  # SPEC, ADRs, documentos do sistema
├── docker-compose.yml     # Postgres 17 + pgvector; com --profile app, também a API
├── Dockerfile             # a imagem da API para o Docker Compose
└── .devcontainer/         # Codespaces
```

## Documentação e decisões

A especificação completa está em [`docs/SPEC.md`](docs/SPEC.md); cada área tem um documento em [`docs/system/`](docs/system/) (em inglês), e cada decisão que mudou o plano virou um ADR:

| ADR | Decisão |
|---|---|
| [0001](docs/adr/0001-normalisation-and-fixed-chunking.md) | Normalização do texto e o `FixedChunker` |
| [0002](docs/adr/0002-free-tier-infrastructure.md) | Infraestrutura no plano gratuito |
| [0003](docs/adr/0003-embeddings-and-vector-search.md) | Embeddings e5 e busca vetorial com HNSW |
| [0004](docs/adr/0004-generation-prompt-and-llm-client.md) | Prompt de geração e o cliente LLM único |
| [0005](docs/adr/0005-llm-provider-after-github-models.md) | Gemini API depois da descontinuação do GitHub Models |
| [0006](docs/adr/0006-golden-set-schema.md) | Schema do golden set e localização de evidências |
| [0007](docs/adr/0007-metrics-and-judges.md) | Métricas de recuperação, juízes e `METRICS_VERSION` |
| [0008](docs/adr/0008-runner-resume-budget-and-aggregation.md) | Runner, retomada, orçamento e agregação |
| [0009](docs/adr/0009-statistics-quality-score-and-report.md) | Estatística, nota de qualidade e relatório |
| [0010](docs/adr/0010-judge-validation.md) | Validação do juiz contra rótulos humanos |
| [0011](docs/adr/0011-evaluation-workflows-and-publishing.md) | Workflows de avaliação e publicação (substituído pelo 0013) |
| [0012](docs/adr/0012-hosted-api-on-railway.md) | API hospedada no Railway (substituído pelo 0016) |
| [0013](docs/adr/0013-ci-and-evaluation-on-railway.md) | CI, avaliação agendada e relatório no Railway (substituído pelo 0016) |
| [0014](docs/adr/0014-measuring-an-uploaded-document.md) | Medir um documento enviado pelo usuário |
| [0015](docs/adr/0015-self-hosted-fonts-and-theme-script.md) | Fontes e script de tema servidos pela própria API |
| [0016](docs/adr/0016-local-only.md) | Só local: sem nuvem, Docker Compose para quem testa |

## Limitações

- **Golden set pequeno:** cerca de 70 perguntas, 21 no `dev`. Intervalos largos são esperados; diferenças de 2 a 3 pontos costumam ser ruído.
- **Juiz LLM:** é um modelo avaliando outro. Sua concordância com humanos é medida (Fase 8), mas os rótulos de fidelidade cobrem só as afirmações que o juiz extraiu.
- **Um corpus, um idioma, um chunker:** CDC em português, cortes por tamanho fixo. Chunker estrutural, busca híbrida, reranker e reescrita de consulta ficam para a v2.
- **Plano gratuito:** a grade completa pode levar vários dias de cota e ainda não rodou com modelo.
- **Sem CI:** nada comenta nem barra PRs automaticamente; os gates locais são a checagem.
- **Sem demonstração online:** para ver funcionando, rode na sua máquina (caminho A leva um comando).

## Próximos passos

- GitHub Action reutilizável para qualquer chatbot avaliar a si mesmo em cada PR.
- Gerador de variações coloquiais (estilo WhatsApp) para revisão humana.
- Novas dimensões da grade: chunker estrutural (um trecho por artigo), busca híbrida, reranker e comparação de geradores por custo por resposta correta.
- Relatório em PDF, sem jargão, para o cliente final.

## In English

rag-bench is a portfolio project: a measuring stick for retrieval-augmented generation on a Brazilian Portuguese customer-support use case, built to show the full RAG cycle, rigorous evaluation (including evaluating the evaluator) and engineering that protects the number.

- **Retrieval** is scored deterministically (Evidence Recall@k, Hit@k, MRR) by character-offset overlap with human-located evidence; no model involved.
- **Answers** are scored by LLM judges (faithfulness, key-point coverage, abstention) that answer Pydantic-validated JSON, use a model other than the generator, and are themselves checked against blind human labels (agreement and Cohen's kappa).
- **Configurations** (chunk size, overlap, top-k) run in a two-stage grid: retrieval for all, generation and judging for a shortlist chosen on `dev` and measured on `test`. Every mean carries a 95% bootstrap interval; a difference whose paired interval includes zero is reported as a tie.
- **Engineering:** one OpenAI-compatible client (content-addressed cache, bounded retries, budget, circuit breaker, error codes), pgvector with HNSW, a resumable runner with immutable run files, a static no-JavaScript report, a token-gated FastAPI playground, tiered quality gates, static guards on module boundaries and HTML sinks, a one-command Docker Compose stack bound to localhost, and a gate that refuses a measurement change without a `METRICS_VERSION` bump.

No results are published yet: the golden set awaits human review. Everything runs locally: `docker compose --profile app up --build` opens the playground at http://localhost:8000, and `uv sync`, `docker compose up -d` and `uv run ragbench run experiments/grid.yaml` run the benchmark; see "Início rápido" above. A technical demo, not legal advice. Code under the MIT licence; the corpus keeps its own terms (`data/corpus/SOURCES.md`).

## Desenvolvimento

```bash
uv run gate --tier T2     # guards, ruff, mypy, testes unitários afetados (veja AGENTS.md › Change tiers)
uv run pytest             # unitários (sem rede)
uv run pytest -m integration   # pgvector + e5 (docker compose up -d antes)
```

## Licença

O código é distribuído sob a [licença MIT](LICENSE). O corpus de exemplo não é coberto por ela: segue os termos registrados em [`data/corpus/SOURCES.md`](data/corpus/SOURCES.md) (texto de lei, sem proteção de direito autoral pela Lei 9.610/98, art. 8º, IV).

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
- README de vitrine do portfólio: destaques técnicos, arquitetura com diagramas, passo a passo da medição, referência da CLI e da API, arquivos de uma execução, engenharia e qualidade, segurança e índice dos ADRs.
- Licença MIT para o código (`LICENSE`); o corpus mantém os próprios termos.
- CI/CD do GitHub Actions removido (a conta bloqueada por cobrança recusava todo job); no lugar, no Railway: o gate T2 no build da imagem, deploy manual, o serviço `eval` com `ragbench eval-job` (desligado até o dono definir orçamento) e o relatório publicado no Postgres e servido pela API em `/site/` (ADR 0013).
- Railway em operação manual: sem deploy automático nem agendamento; a API dorme quando ociosa e os índices são construídos uma vez por deploy (pré-deploy), para acordar rápido (ADR 0013).
- Página `/upload` para medir um documento do usuário (ADR 0014): até 50 KB e 5 perguntas com evidência; Recall@k, Hit@k e MRR com IC 95% em todas as configurações da grade, sem chamar modelo, e geração com juiz (fidelidade, abstenção, qualidade) na configuração escolhida, dentro do limite de chamadas. Sem estado: nada vai para `runs/`, para o banco ou para o relatório.
- Modelos só remotos: sem suporte a LLM local; `LLM_BASE_URL` e `LLM_API_KEY` são obrigatórias para chamar um modelo, e a API sem a chave mostra as páginas e recusa perguntas com `config_missing`.
- Visual do playground e de `/upload` refeito a partir do design no canvas: paleta clara e escura, fontes do design (Montserrat, IBM Plex, Lora) empacotadas e servidas pela própria API em `/static/`, e chave de tema com ícones Tabler que lembra a escolha no navegador (ADR 0015).
- Só local (ADR 0016): o projeto saiu do Railway e roda na máquina de quem testa. `docker compose --profile app up --build` sobe o Postgres e a API em http://localhost:8000; saem `ragbench eval-job`, o relatório servido em `/site/` e o gate no build da imagem. README com os dois caminhos (Docker Compose e uv) e o token de acesso explicado.
- Sem chave, o projeto já mostra o RAG funcionando: o playground exibe os trechos recuperados e o upload mede a recuperação, sem token; o token passa a proteger só o que chama o modelo. README com o passo a passo da chave gratuita da Gemini.
- Modelo local para as telas (ADR 0017): o Docker Compose sobe o Ollama, na GPU (`--profile ollama-gpu`) ou na CPU (`--profile ollama`), com `gemma3:4b` gerando e `qwen2.5:3b` julgando; as telas usam `GEN_MODEL`/`JUDGE_MODEL`, e o benchmark continua com os modelos da grade.

## Measurement changelog

- METRICS_VERSION 11 (só local, ADR 0016): nenhum número muda. Saem de `Settings` `RAGBENCH_EVAL_MAX_CALLS` e `RAGBENCH_PUBLISH`, e de `store/` a tabela do relatório publicado; a versão sobe porque `config.py` e `store/` são caminhos de medição.
- METRICS_VERSION 10 (página de upload): nenhum número muda. `runner.adhoc` deixa de quebrar quando uma geração volta truncada (a linha de erro só tem as métricas da pergunta) e limita pergunta e evidência a 1000 e 2000 caracteres.
- METRICS_VERSION 9 (página de upload, ADR 0014): nenhum número muda. `Settings` ganha os limites do upload, `ingest` ganha `document_from_text` (o mesmo caminho de `load_document`), `runner` ganha `adhoc`, e `evaluate_unit` só julga cobertura quando a pergunta tem pontos-chave, o que toda pergunta respondível do golden set tem.
- METRICS_VERSION 8 (CI no Railway): nenhum número muda. `Settings` ganha `RAGBENCH_EVAL_MAX_CALLS` e `RAGBENCH_PUBLISH`, e `store/` ganha a tabela do relatório publicado (ADR 0013); a versão sobe porque `config.py` e `store/` são caminhos de medição.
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
