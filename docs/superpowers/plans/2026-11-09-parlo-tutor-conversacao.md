# Parlo Módulo 1 (Tutor de conversação) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Web app onde o dono conversa por texto com um tutor Claude em cenários com palavras-alvo do dataset Oxford, recebe correções e relatório, e visitantes testam uma demo limitada.

**Architecture:** Monorepo com `backend/` (FastAPI async, SQLAlchemy 2 + asyncpg, Alembic, Postgres) e `frontend/` (Vite + React + TS). O backend é dividido em módulos por responsabilidade (`vocab`, `scenarios`, `llm`, `sessions`, `auth`, `tutor`, `reports`, `api`, `jobs`); o `tutor` só conhece texto e o `llm` é um Protocol com implementação Anthropic e Fake. Cada turno faz duas chamadas em paralelo (resposta em streaming SSE + análise estruturada).

**Tech Stack:** Python 3.15.1, uv, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async), asyncpg, Alembic, anthropic SDK, argon2-cffi, itsdangerous, kagglehub, PyYAML, pytest, pytest-asyncio, testcontainers, httpx, ruff, mypy. Node LTS, Vite, React, TypeScript, React Router, lucide-react, Vitest, Testing Library, Playwright, ESLint.

**Spec:** `docs/superpowers/specs/2026-11-09-parlo-tutor-conversacao-design.md`

## Global Constraints

- `backend/pyproject.toml`: `requires-python = ">=3.15,<3.16"`; `backend/.python-version`: `3.15.1`.
- Toda dependência, imagem Docker, versão de Node e action de CI: versão **estável mais atual, verificada no registry oficial no momento em que for adicionada**, fixada exata (`uv.lock`, `package-lock.json`, tags com versão, actions com tag de versão). Nada de beta/RC.
- Antes de escrever qualquer código que use o SDK Anthropic, carregar a skill `claude-api` e seguir dela: IDs de modelo, mecanismo de saída estruturada, prompt caching e preços.
- Modelos padrão: dono `claude-sonnet-5-5`, demo `claude-haiku-5-5` (confirmar com a skill `claude-api`).
- Constantes do spec: 6 palavras-alvo por sessão; peso reduzido para `correct_count >= 3`; dono 30 turnos por sessão; demo 8 turnos; 1 sessão por visitante; dados de visitante apagados após 24h.
- Identificadores de código em inglês. Textos da interface em pt-BR. O tutor conversa em inglês; `explanation` das correções e o feedback do relatório em pt-BR.
- UI: sem gradiente roxo; sem botões pílula (`border-radius` máximo 8px em botões); ícones só de `lucide-react`; sem emojis como ícones; movimento só funcional e desligado sob `prefers-reduced-motion: reduce`; sem cursor customizado; sem métricas, depoimentos ou contadores inventados; sem selo "feito com IA"; favicon próprio; Privacidade e Termos linkados no rodapé; demo identificada como demo.
- Sem travessões (`—` ou `–`) em textos da interface, README e docs públicas.
- O CSV do dataset nunca é versionado; o README explica o download e credita o autor e a licença do dataset no Kaggle.
- Variáveis de ambiente (prefixo `PARLO_`): `DATABASE_URL`, `ANTHROPIC_API_KEY` (sem prefixo, padrão do SDK), `LLM_PROVIDER` (`anthropic` | `fake`), `OWNER_MODEL`, `DEMO_MODEL`, `MODEL_PRICES` (JSON `{model: {input, output, cache_read}}` em USD por milhão de tokens), `OWNER_USERNAME`, `OWNER_PASSWORD_HASH`, `SECRET_KEY`, `DEMO_DAILY_BUDGET_USD`, `TRUST_PROXY` (bool), `CORS_ORIGINS`, `COOKIE_SECURE` (bool).
- Testes de backend exigem Postgres: usam `PARLO_TEST_DATABASE_URL` se definida, senão sobem um container via testcontainers (Docker Desktop precisa estar rodando).

## Review Focus

- Mensagem vazia, só espaços ou com mais de 2000 caracteres: rejeitada com 422 sem chamar o LLM. Teste na Task 10.
- Duplo envio (segundo POST de turno enquanto a última mensagem do usuário ainda não tem resposta): 409 `turn_in_progress`; o caminho certo é o endpoint de retry. Teste na Task 10.
- Visitante acessando sessão do dono ou de outro visitante (ou dono acessando por id inexistente): 404, nunca 403 que revele existência. Teste na Task 10.
- Análise do LLM com palavras fora da lista, caixa diferente ou palavras-alvo ausentes: normalizar sem diferenciar maiúsculas, ignorar desconhecidas, completar ausentes como `not_used`. Teste na Task 9.
- Encerrar uma sessão já encerrada ou pedir o relatório duas vezes: idempotente, devolve o relatório salvo sem nova chamada ao LLM e sem contar o progresso de novo. Teste na Task 11.

---

## File Structure

```
parlo/
  docker-compose.yml                 Postgres local
  .github/workflows/ci.yml
  README.md
  backend/
    pyproject.toml  .python-version  alembic.ini  Dockerfile  scenarios.yaml
    migrations/                       Alembic (env.py + versions/)
    src/parlo/
      config.py                       Settings (pydantic-settings)
      db.py                           Base, engine, session factory, get_db
      app.py                          create_app(), lifespan, routers
      cli.py                          `parlo` CLI (import-words, cleanup)
      vocab/models.py importer.py selection.py
      scenarios/loader.py
      llm/base.py fake.py anthropic_client.py pricing.py factory.py
      sessions/models.py repository.py
      auth/models.py passwords.py tokens.py actors.py demo.py
      tutor/analysis.py prompts.py engine.py
      reports/scoreboard.py generator.py
      api/scenarios.py auth.py sessions.py schemas.py sse.py
      jobs/cleanup.py
    tests/  conftest.py + test_<módulo>.py
    evals/  cases.yaml run.py
  frontend/
    package.json vite.config.ts index.html public/favicon.svg
    src/main.tsx App.tsx styles/tokens.css
    src/api/client.ts sse.ts types.ts
    src/components/Footer.tsx CorrectionBlock.tsx Scoreboard.tsx TargetWords.tsx
    src/pages/Home.tsx Login.tsx NewSession.tsx Chat.tsx Report.tsx History.tsx Privacy.tsx Terms.tsx NotFound.tsx
    e2e/flow.spec.ts playwright.config.ts
```

---

### Task 1: Scaffold do backend, config, banco e harness de testes

**Files:**
- Create: `docker-compose.yml`, `.gitignore`, `backend/pyproject.toml`, `backend/.python-version`, `backend/alembic.ini`, `backend/migrations/env.py`, `backend/src/parlo/{__init__,config,db,app}.py`, `backend/tests/conftest.py`
- Test: `backend/tests/test_app.py`

**Interfaces:**
- Produces:
  - `parlo.config.Settings` (todos os campos de Global Constraints; `model_prices: dict[str, ModelPrice]` com `ModelPrice(input: Decimal, output: Decimal, cache_read: Decimal)`); `get_settings() -> Settings` (cacheado).
  - `parlo.db.Base` (DeclarativeBase), `make_engine(url: str) -> AsyncEngine`, `make_session_factory(engine) -> async_sessionmaker[AsyncSession]`, dependência `get_db(request) -> AsyncIterator[AsyncSession]` (lê a factory de `app.state.session_factory`).
  - `parlo.app.create_app(settings: Settings | None = None, llm: LLMClient | None = None) -> FastAPI`; rota `GET /api/health -> {"status": "ok"}`.
  - Fixtures em `conftest.py`: `settings` (Settings de teste com `llm_provider="fake"`), `engine` (escopo de sessão, roda `alembic upgrade head`), `db` (AsyncSession; após cada teste faz `TRUNCATE ... RESTART IDENTITY CASCADE` em todas as tabelas exceto `alembic_version`), `client` (`httpx.AsyncClient` com `ASGITransport` sobre `create_app`).

- [ ] **Step 1:** `uv init` em `backend/` como pacote `src/parlo`; adicionar dependências de Tech Stack (versões estáveis atuais, verificadas); configurar ruff, mypy strict e pytest (`asyncio_mode = "auto"`) no `pyproject.toml`. `docker-compose.yml` com Postgres (tag de versão estável atual) na porta 5432. `.gitignore` inclui `.env`, `*.csv`, `node_modules/`, `.venv/`.
- [ ] **Step 2: Write the failing test** `test_health_returns_ok`: `GET /api/health` → 200, `{"status": "ok"}`.
- [ ] **Step 3:** Rodar `uv run pytest tests/test_app.py -v` (em `backend/`). Expected: FAIL (import error).
- [ ] **Step 4:** Implementar `config.py`, `db.py`, `app.py`, `alembic.ini` + `migrations/env.py` (async, `target_metadata = Base.metadata`, importa todos os módulos de models) e as fixtures.
- [ ] **Step 5:** Rodar `uv run pytest -v`, `uv run ruff check .`, `uv run mypy src`. Expected: tudo verde.
- [ ] **Step 6: Commit** `chore: scaffold do backend com config, banco e testes`.

---

### Task 2: Vocab, modelo e importação do CSV

**Files:**
- Create: `backend/src/parlo/vocab/{__init__,models,importer}.py`, `backend/src/parlo/cli.py`, migration `0001_words`
- Test: `backend/tests/test_vocab_importer.py`, fixture `backend/tests/data/words_sample.csv` (5 linhas copiadas do CSV real, incluindo IPA com caracteres não ASCII)

**Interfaces:**
- Produces:
  - `Word` (tabela `words`): `id: int`, `word: str` (unique), `ipa: str`, `level: str` (`beginner` | `intermediate` | `advanced`), `categories: list[str]` (ARRAY Text), `definition: str`, `examples: list[str]`, `usage_notes: str`, `collocations: list[str]`.
  - `async def import_words(db: AsyncSession, csv_path: Path) -> int` (retorna linhas processadas; upsert por `word` com `ON CONFLICT DO UPDATE`).
  - CLI `parlo import-words <csv_path>` e `parlo import-words --download` (baixa via `kagglehub.dataset_download("mohammadkhr/oxford-english-vocabulary-with-ipa-and-collocations")` e importa `oxford_english_vocabulary.csv`). Script registrado em `[project.scripts]`.

- [ ] **Step 1: Write failing tests:**
  - `test_import_parses_json_list_columns`: após importar o sample, a palavra `a couple` tem `categories == ["Everyday Conversation"]`, `len(examples) == 2`, `ipa` igual ao do CSV (UTF-8 preservado).
  - `test_import_is_idempotent`: importar 2 vezes → `count(words) == 5`.
  - `test_import_updates_existing_word`: importar, alterar a `definition` de uma linha numa cópia do CSV, reimportar → definição nova no banco.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_vocab_importer.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar model, migration, `import_words` (`csv.DictReader` com `encoding="utf-8"`, `json.loads` nas colunas de lista) e CLI (argparse).
- [ ] **Step 4:** Rodar os testes. Expected: PASS.
- [ ] **Step 5:** Verificar a licença do dataset na página do Kaggle e anotar autor + licença em `docs/dataset.md` (será usado no README e no rodapé).
- [ ] **Step 6: Commit** `feat(vocab): modelo de palavras e importação do CSV`.

---

### Task 3: Seleção de palavras-alvo

**Files:**
- Create: `backend/src/parlo/vocab/selection.py`
- Test: `backend/tests/test_vocab_selection.py`

**Interfaces:**
- Consumes: `Word` (Task 2). Lê `word_progress.correct_count` via um parâmetro, sem depender da Task 7.
- Produces: `async def pick_target_words(db: AsyncSession, *, level: str, categories: list[str], mastered_ids: set[int], rng: random.Random, count: int = 6) -> list[Word]`.

Algoritmo: candidatos = palavras do `level` cujas `categories` intersectam (`&&`) as do cenário. Sorteio ponderado sem reposição: peso `1.0`, ou `0.25` se `id in mastered_ids`. Se houver menos de `count` candidatos, completar com palavras do mesmo nível fora dos candidatos (mesma regra de peso). Nunca repetir palavra.

- [ ] **Step 1: Write failing tests** (com fixture que insere ~20 palavras controladas):
  - `test_picks_six_from_matching_level_and_categories`: todas as 6 têm o nível pedido e ao menos uma categoria em comum.
  - `test_fills_from_same_level_when_not_enough_matches`: só 2 candidatos → retorna 6, os 2 incluídos, todas do mesmo nível.
  - `test_no_duplicates`.
  - `test_mastered_words_are_less_likely`: com `rng = random.Random(seed)` em 500 sorteios, a frequência de uma palavra dominada é menor que a de uma não dominada.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_vocab_selection.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar `pick_target_words`.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `feat(vocab): seleção ponderada de palavras-alvo`.

---

### Task 4: Cenários

**Files:**
- Create: `backend/scenarios.yaml`, `backend/src/parlo/scenarios/{__init__,loader}.py`, `backend/src/parlo/api/scenarios.py`
- Test: `backend/tests/test_scenarios.py`

**Interfaces:**
- Produces:
  - `Scenario` (Pydantic, frozen): `id: str`, `title: str`, `description: str`, `type: Literal["practice", "interview"]`, `categories: list[str]`, `levels: list[Level]`, `tutor_role: str`.
  - `load_scenarios(path: Path) -> dict[str, Scenario]` (valida ids únicos e que toda categoria existe no dataset; a validação de categoria recebe `known_categories: set[str] | None`).
  - `app.state.scenarios: dict[str, Scenario]` carregado no lifespan.
  - `GET /api/scenarios -> list[{id, title, description, type, levels}]` (não expõe `tutor_role`).

Cenários mínimos (ids): `tech-interview` (interview; Work, Technology, Business, Communication), `behavioral-interview` (interview; Work, Communication, Personal Development, Emotions), `work-meeting` (practice; Business, Work, Communication), `travel` (practice; Travel, Transport, Food), `small-talk` (practice; Everyday Conversation, Everyday Life, Relationships), `doctor-visit` (practice; Health, Everyday Life). Todos com os 3 níveis. `tutor_role` em inglês, 3 a 6 frases, descrevendo quem o tutor é e o objetivo da conversa.

- [ ] **Step 1: Write failing tests:** `test_loads_all_scenarios` (6 ids acima); `test_rejects_duplicate_ids` (YAML temporário → `ValueError`); `test_rejects_unknown_category`; `test_list_route_hides_tutor_role` (resposta sem a chave `tutor_role`).
- [ ] **Step 2:** Rodar `uv run pytest tests/test_scenarios.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar YAML, loader e rota.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `feat(scenarios): cenários curados e rota de listagem`.

---

### Task 5: Módulo `llm`: contrato, Fake e preços

**Files:**
- Create: `backend/src/parlo/llm/{__init__,base,fake,pricing}.py`
- Test: `backend/tests/test_llm_fake.py`, `backend/tests/test_llm_pricing.py`

**Interfaces:**
- Produces (`llm/base.py`):
  - `ChatMessage(role: Literal["user", "assistant"], content: str)` (dataclass frozen).
  - `SystemPrompt(stable: str, volatile: str = "")`: `stable` é a parte cacheável.
  - `Usage(model: str, input_tokens: int, output_tokens: int, cache_read_tokens: int = 0)`.
  - Eventos de stream: `TextDelta(text: str)`, `StreamDone(usage: Usage)`.
  - Erros: `LLMError(Exception)`, `LLMInvalidOutput(LLMError)`.
  - `class LLMClient(Protocol)`:
    - `def stream_text(self, *, model: str, system: SystemPrompt, messages: list[ChatMessage], max_tokens: int) -> AsyncIterator[TextDelta | StreamDone]`
    - `async def structured[T: BaseModel](self, *, model: str, system: SystemPrompt, messages: list[ChatMessage], schema: type[T], max_tokens: int) -> tuple[T, Usage]`
- Produces (`llm/fake.py`): `FakeLLM(replies: list[str | Exception] | None = None, structured_responses: list[BaseModel | Exception] | None = None, responder: Callable[[type[BaseModel], list[ChatMessage]], BaseModel] | None = None, fail_stream_after_chunks: int | None = None)`. Consome as listas em ordem; quando vazias usa a resposta padrão `"That sounds great. Tell me more."` e `responder`. Registra `calls: list[dict]` para asserções. Stream divide a resposta em pedaços por palavra.
- Produces (`llm/pricing.py`): `estimate_cost(usage: Usage, prices: dict[str, ModelPrice]) -> Decimal`; modelo ausente em `prices` → `LLMError`.

- [ ] **Step 1: Write failing tests:**
  - `test_fake_streams_reply_then_done`: concatenar `TextDelta` == resposta; último evento é `StreamDone`.
  - `test_fake_raises_scripted_exception`.
  - `test_fake_fail_stream_after_chunks_raises_llm_error` após N deltas.
  - `test_fake_structured_returns_scripted_then_responder`.
  - `test_estimate_cost`: `Usage(m, 1_000_000, 500_000, 200_000)` com preços `{input: 3, output: 15, cache_read: 0.3}` → `Decimal("10.56")`. (A conta trata `input_tokens` como não cacheado, `cache_read_tokens` à parte, conforme a convenção de uso do SDK confirmada na skill `claude-api`.)
  - `test_estimate_cost_unknown_model_raises`.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_llm_fake.py tests/test_llm_pricing.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `feat(llm): contrato, cliente fake e estimativa de custo`.

---

### Task 6: Cliente Anthropic e factory

**Files:**
- Create: `backend/src/parlo/llm/{anthropic_client,factory}.py`
- Test: `backend/tests/test_llm_anthropic.py`

**Interfaces:**
- Consumes: contrato da Task 5.
- Produces: `AnthropicLLM(client: anthropic.AsyncAnthropic)` implementando `LLMClient`; `make_llm(settings: Settings) -> LLMClient` (`fake` → `FakeLLM(responder=demo_responder)`, `anthropic` → `AnthropicLLM`). `demo_responder` é definido na Task 9 e importado aqui por nome (`parlo.tutor.engine.demo_responder`); até a Task 9 existir, `make_llm` com `fake` usa `FakeLLM()`.

Regras: `SystemPrompt.stable` vai num bloco de system com cache control; `volatile` em bloco separado sem cache. `structured` usa o mecanismo de saída estruturada recomendado pela skill `claude-api` com o JSON Schema de `schema`, valida com `schema.model_validate` e levanta `LLMInvalidOutput` em erro de validação. Erros do SDK (`APIError`, timeout) viram `LLMError`. Timeout de 60s por chamada.

- [ ] **Step 1: Write failing tests** usando `anthropic.AsyncAnthropic(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))`:
  - `test_request_marks_stable_system_block_cacheable`: inspeciona o corpo enviado.
  - `test_stream_yields_deltas_and_usage` (handler devolve um stream SSE no formato da API).
  - `test_structured_validates_output`.
  - `test_structured_invalid_output_raises_llm_invalid_output`.
  - `test_api_error_becomes_llm_error` (handler retorna 500).
- [ ] **Step 2:** Rodar `uv run pytest tests/test_llm_anthropic.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5:** Smoke manual (opcional, exige `ANTHROPIC_API_KEY`): `uv run python -c` chamando `stream_text` com o modelo da demo; confirmar texto e `Usage`.
- [ ] **Step 6: Commit** `feat(llm): cliente Anthropic com cache e saída estruturada`.

---

### Task 7: Persistência de sessões

**Files:**
- Create: `backend/src/parlo/sessions/{__init__,models,repository}.py`, `backend/src/parlo/auth/models.py`, migration `0002_sessions`
- Test: `backend/tests/test_sessions_repository.py`

**Interfaces:**
- Produces (tabelas, conforme spec 4.1, mais):
  - `visitors`: `id: UUID`, `ip: str`, `created_at`.
  - `sessions.visitor_id` com FK `visitors.id ON DELETE CASCADE`; `sessions.report_feedback: JSONB | None` (feedback gerado, guardado para relatório idempotente). Tabelas filhas (`session_words`, `messages`, `analyses`) com FK `ON DELETE CASCADE` para `sessions`; `llm_usage.session_id` é anulável com `ON DELETE SET NULL` (o teto diário da demo precisa do histórico de gasto mesmo após a limpeza).
  - `OwnerKind = Literal["owner", "visitor"]`.
- Produces (`repository.py`, todas `async`, recebem `db: AsyncSession`):
  - `create_session(db, *, owner_kind, visitor_id: UUID | None, scenario_id: str, level: str, word_ids: list[int]) -> SessionRow`
  - `get_session(db, session_id: UUID) -> SessionRow | None` (com `words` carregadas)
  - `add_message(db, session_id, role: Literal["user", "tutor"], content: str) -> Message` (`position` = próximo inteiro)
  - `list_messages(db, session_id) -> list[Message]` (ordem por `position`)
  - `last_message(db, session_id) -> Message | None`
  - `count_user_turns(db, session_id) -> int`
  - `save_analysis(db, *, message_id: int, status: Literal["ok", "unavailable"], corrections: list[dict], word_usage: list[dict]) -> None` (upsert por `message_id`)
  - `list_analyses(db, session_id) -> list[Analysis]`
  - `finish_session(db, session_id, feedback: dict) -> None` (status `finished`, `finished_at`, `report_feedback`)
  - `record_usage(db, *, session_id, owner_kind, usage: Usage, cost: Decimal) -> None`
  - `demo_spend_since(db, since: datetime) -> Decimal`
  - `get_mastered_word_ids(db) -> set[int]` (`correct_count >= 3`)
  - `apply_word_progress(db, statuses: dict[int, WordStatus]) -> None` (incrementa o contador do status; atualiza `last_seen_at`)
  - `list_owner_sessions(db) -> list[SessionRow]` (mais recentes primeiro)
  - `WordStatus = Literal["used_correctly", "used_incorrectly", "not_used"]`

- [ ] **Step 1: Write failing tests:** `test_add_message_assigns_sequential_positions`; `test_count_user_turns_ignores_tutor_messages`; `test_save_analysis_upserts`; `test_demo_spend_since_sums_only_visitor_usage_in_window`; `test_apply_word_progress_increments_counts` (aplicar 2 vezes → `correct_count == 2`); `test_get_mastered_word_ids_threshold_is_three`; `test_deleting_visitor_cascades_to_sessions_and_messages`.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_sessions_repository.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar models, migration e repositório.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `feat(sessions): modelos e repositório de sessões`.

---

### Task 8: Autenticação do dono e visitante da demo

**Files:**
- Create: `backend/src/parlo/auth/{__init__,passwords,tokens,actors,demo}.py`, `backend/src/parlo/api/auth.py`
- Test: `backend/tests/test_auth.py`

**Interfaces:**
- Consumes: `visitors` (Task 7), `Settings`.
- Produces:
  - `hash_password(p: str) -> str`, `verify_password(p: str, h: str) -> bool` (argon2-cffi). CLI `parlo hash-password` imprime o hash para colocar em `PARLO_OWNER_PASSWORD_HASH`.
  - Cookie `parlo_session` assinado com itsdangerous (`SECRET_KEY`), conteúdo `{"kind": "owner"}` ou `{"kind": "visitor", "visitor_id": "<uuid>"}`; httpOnly, `SameSite=Lax`, `Secure` = `settings.cookie_secure`; validade 30 dias (dono) e 24h (visitante).
  - `Actor(kind: OwnerKind, visitor_id: UUID | None)`; dependências `get_actor(request) -> Actor` (401 sem cookie válido ou visitante inexistente) e `require_owner(actor) -> Actor` (401 se não for dono).
  - `client_ip(request, settings) -> str` (primeiro IP de `X-Forwarded-For` se `trust_proxy`, senão `request.client.host`).
  - Rotas: `POST /api/auth/login {username, password}` → 204 + cookie, 401 em erro (mesma mensagem para usuário ou senha errados); `POST /api/auth/logout` → 204 e apaga cookie; `GET /api/auth/me` → `{"kind": ...}`; `POST /api/demo/start` → 201 + cookie de visitante.
  - Rate limit da demo: máximo 3 visitantes criados por IP nas últimas 24h → 429 `{"code": "demo_rate_limited"}`. Teto global: se `demo_spend_since(início do dia UTC) >= demo_daily_budget_usd` → 429 `{"code": "demo_budget_exhausted"}`. Função `ensure_demo_budget(db, settings) -> None` exportada para a Task 9.

- [ ] **Step 1: Write failing tests:** `test_login_sets_cookie_and_me_returns_owner`; `test_login_wrong_password_401`; `test_logout_clears_cookie`; `test_tampered_cookie_401`; `test_demo_start_creates_visitor`; `test_fourth_demo_start_same_ip_is_rate_limited`; `test_demo_start_refused_when_budget_exhausted` (inserir `llm_usage` de visitante acima do teto); `test_forwarded_for_used_only_when_trust_proxy`.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_auth.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `feat(auth): login do dono e visitante da demo com limites`.

---

### Task 9: Motor do tutor

**Files:**
- Create: `backend/src/parlo/tutor/{__init__,analysis,prompts,engine}.py`
- Test: `backend/tests/test_tutor_engine.py`, `backend/tests/test_tutor_analysis.py`

**Interfaces:**
- Consumes: `LLMClient`, `estimate_cost` (Task 5), repositório (Task 7), `Scenario` (Task 4), `ensure_demo_budget` (Task 8).
- Produces (`analysis.py`):
  - `Correction(original: str, suggestion: str, kind: Literal["grammar", "vocab", "naturalness"], explanation: str)`
  - `WordUsage(word: str, status: WordStatus)`
  - `TurnAnalysis(corrections: list[Correction], word_usage: list[WordUsage])`
  - `normalize_word_usage(analysis: TurnAnalysis, targets: dict[str, int]) -> list[dict]` → `[{"word_id": int, "status": WordStatus}]` com uma entrada por palavra-alvo: comparação case-insensitive e sem espaços nas pontas; palavras desconhecidas ignoradas; ausentes viram `not_used`.
- Produces (`prompts.py`): `tutor_system(scenario: Scenario, level: str, words: list[Word]) -> SystemPrompt` e `analysis_system(level: str, words: list[Word]) -> SystemPrompt`. Ambos com tudo em `stable` (cenário e palavras são fixos na sessão). O prompt do tutor: manter o papel do cenário, adequar a linguagem ao nível, criar oportunidades para o usuário usar as palavras-alvo sem listá-las, não corrigir erros na conversa, respostas de 1 a 4 frases terminando com algo que puxe a resposta do usuário. O prompt de análise: analisar só a última mensagem do usuário, `explanation` em pt-BR, classificar cada palavra-alvo.
- Produces (`engine.py`):
  - `TurnLimits`: `OWNER_MAX_TURNS = 30`, `DEMO_MAX_TURNS = 8`. `HISTORY_MAX_MESSAGES = 20`: só as 20 mensagens mais recentes vão para o LLM (resposta e análise).
  - Eventos: `TutorDelta(text)`, `TutorDone(message_id: int)`, `AnalysisReady(message_id: int, status: Literal["ok", "unavailable"], analysis: TurnAnalysis | None)`, `TurnFailed(code: Literal["reply_failed"])`, `SessionFinished()`.
  - `TutorDeps(llm: LLMClient, session_factory: async_sessionmaker, settings: Settings, scenarios: dict[str, Scenario])`.
  - `async def start_turn(deps, session: SessionRow, user_text: str) -> AsyncIterator[TurnEvent]`: salva a mensagem do usuário e executa `_run_reply_and_analysis`.
  - `async def retry_reply(deps, session: SessionRow) -> AsyncIterator[TurnEvent]`: regenera só a resposta para a última mensagem do usuário (a análise dela já existe).
  - `demo_responder(schema, messages) -> BaseModel`: para `TurnAnalysis` devolve uma correção `grammar` (`original="I is"`, `suggestion="I am"`) se a última mensagem contiver `"I is"`, senão listas vazias; para `ReportFeedback` (Task 11) devolve 2 pontos fixos.

Comportamento de `_run_reply_and_analysis` (cada ramo com seu `AsyncSession` próprio da factory):
1. Se o dono da sessão é visitante: `ensure_demo_budget` (falha → propaga a exceção HTTP 429 antes de qualquer chamada).
2. Disparar a análise como `asyncio.Task` e consumir o stream da resposta, emitindo `TutorDelta`. Modelo = `owner_model` ou `demo_model`.
3. Stream completo: salvar mensagem `tutor`, registrar uso e custo, emitir `TutorDone`. `LLMError` no stream: não salvar nada parcial, emitir `TurnFailed("reply_failed")` (a análise continua).
4. Análise: `structured` com `TurnAnalysis`; em `LLMError` (inclui inválido) tentar 1 vez de novo; se falhar, `save_analysis(status="unavailable")` e agendar uma nova tentativa em background (`asyncio.create_task`, guarda referência num set em `deps`) que sobrescreve com `ok` se der certo. Registrar uso de cada chamada que retornou.
5. Emitir `AnalysisReady` só se o cenário for `practice`.
6. Se `count_user_turns >= limite`: emitir `SessionFinished()` (a geração do relatório é feita pela rota, Task 11).

- [ ] **Step 1: Write failing tests** (`test_tutor_analysis.py`): `test_normalize_is_case_insensitive`; `test_normalize_ignores_unknown_words`; `test_normalize_fills_missing_targets_as_not_used`.
- [ ] **Step 2: Write failing tests** (`test_tutor_engine.py`, com `FakeLLM` e uma sessão criada via repositório):
  - `test_practice_turn_emits_deltas_done_and_analysis` (ordem: deltas, `TutorDone`; `AnalysisReady` presente com `status="ok"`).
  - `test_interview_turn_hides_analysis_but_saves_it`.
  - `test_reply_failure_keeps_user_message_and_emits_reply_failed`.
  - `test_stream_interrupted_discards_partial_reply` (`fail_stream_after_chunks=2` → nenhuma mensagem `tutor` salva).
  - `test_invalid_analysis_retried_once_then_unavailable` (2 `LLMInvalidOutput` → `status="unavailable"`; a conversa segue).
  - `test_usage_recorded_per_call_with_cost`.
  - `test_demo_turn_refused_when_budget_exhausted` (429, nenhuma chamada ao LLM, mensagens anteriores intactas).
  - `test_session_finished_emitted_at_demo_limit` (8º turno de visitante).
  - `test_retry_reply_regenerates_without_new_user_message`.
  - `test_history_sent_to_llm_is_capped_at_20_messages` (sessão com 25 mensagens → `FakeLLM.calls[-1]["messages"]` tem 20, terminando na mensagem nova).
- [ ] **Step 3:** Rodar `uv run pytest tests/test_tutor_analysis.py tests/test_tutor_engine.py -v`. Expected: FAIL.
- [ ] **Step 4:** Implementar `analysis.py`, `prompts.py`, `engine.py`; trocar `make_llm` (Task 6) para usar `demo_responder`.
- [ ] **Step 5:** Rodar. Expected: PASS.
- [ ] **Step 6: Commit** `feat(tutor): motor de turno com resposta em stream e análise`.

---

### Task 10: Rotas de sessão e SSE

**Files:**
- Create: `backend/src/parlo/api/{sessions,schemas,sse}.py`
- Test: `backend/tests/test_api_sessions.py`

**Interfaces:**
- Consumes: `get_actor`, `require_owner` (Task 8), engine (Task 9), `pick_target_words` (Task 3), repositório (Task 7).
- Produces (rotas; toda sessão é visível só para o seu dono: dono vê `owner_kind="owner"`, visitante vê só as do seu `visitor_id`; qualquer outra → 404):
  - `POST /api/sessions {scenario_id, level}` → 201 `SessionOut {id, scenario: {id, title, type}, level, status, target_words: [{id, word, ipa, definition}], turn_limit}`. Cenário inexistente ou nível fora de `scenario.levels` → 422. Visitante com sessão já existente → 409 `{"code": "demo_session_used"}`; visitante checa `ensure_demo_budget`.
  - `GET /api/sessions` (dono) → lista `{id, scenario_title, level, status, created_at}`.
  - `GET /api/sessions/{id}` → `SessionOut` + `messages: [{id, role, content}]` + `analyses: [{message_id, status, corrections, word_usage}]`. Em `interview` com status `active`, `analyses` vem vazia.
  - `POST /api/sessions/{id}/turns {text}` → `text/event-stream`. `text` com `strip()` vazio ou mais de 2000 caracteres → 422. Sessão `finished` → 409 `{"code": "session_finished"}`. Última mensagem é do usuário → 409 `{"code": "turn_in_progress"}`.
  - `POST /api/sessions/{id}/turns/retry` → `text/event-stream`; 409 `{"code": "nothing_to_retry"}` se a última mensagem não for do usuário.
  - Eventos SSE (`event:` + `data:` JSON): `tutor_delta {text}`, `tutor_done {message_id}`, `analysis {message_id, status, corrections, word_usage}`, `error {code}`, `session_finished {}`. Serialização em `sse.py`: `format_event(name: str, data: dict) -> str`.
  - Usar o suporte nativo de SSE do FastAPI se a versão fixada tiver; senão `StreamingResponse` com `format_event`.

- [ ] **Step 1: Write failing tests:**
  - `test_create_session_returns_six_target_words` (com palavras inseridas).
  - `test_create_session_rejects_level_not_in_scenario`.
  - `test_visitor_second_session_conflict`.
  - `test_turn_streams_events_in_order` (parsear o corpo SSE).
  - `test_turn_rejects_blank_and_too_long_text` (`"   "` e `"a" * 2001` → 422; `FakeLLM.calls` vazio).
  - `test_turn_in_progress_conflict` (inserir mensagem do usuário sem resposta → 409 `turn_in_progress`).
  - `test_retry_after_reply_failed`.
  - `test_cross_actor_access_returns_404` (visitante A, visitante B e dono, em `GET`, `turns` e `retry`).
  - `test_interview_session_hides_analyses_while_active`.
  - `test_unauthenticated_401`.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_api_sessions.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar a suíte inteira `uv run pytest -v`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): rotas de sessão e turno via SSE`.

---

### Task 11: Relatório final

**Files:**
- Create: `backend/src/parlo/reports/{__init__,scoreboard,generator}.py`; Modify: `backend/src/parlo/api/sessions.py`
- Test: `backend/tests/test_reports.py`

**Interfaces:**
- Consumes: repositório, `LLMClient`, `Analysis`.
- Produces:
  - `compute_scoreboard(word_ids: list[int], analyses: list[Analysis]) -> dict[int, WordStatus]`: `used_correctly` se algum turno marcou correto; senão `used_incorrectly` se algum marcou errado; senão `not_used`. Análises `unavailable` não contam.
  - `group_corrections(analyses) -> dict[str, list[Correction]]` por `kind`.
  - `ReportFeedback(improvements: list[str] (2 a 3 itens, validado), interview: InterviewAssessment | None)`, `InterviewAssessment(clarity: str, structure: str, vocabulary: str)`.
  - `async def finish_and_report(deps: TutorDeps, session_id: UUID) -> Report`: se a sessão já está `finished`, monta o relatório a partir de `report_feedback` salvo, sem chamar o LLM e sem tocar em `word_progress`. Senão: calcula o placar, gera `ReportFeedback` via `llm.structured` (falha → `improvements=[]`, `interview=None` e o relatório sai mesmo assim), chama `finish_session`, e se for sessão do dono chama `apply_word_progress(placar)`.
  - `Report {session_id, scenario, scoreboard: [{word_id, word, ipa, definition, example, status}], corrections_by_kind, feedback: ReportFeedback | null, unavailable_turns: int}` (`example` = primeiro de `examples`).
  - Rotas: `POST /api/sessions/{id}/finish` → `Report`; `GET /api/sessions/{id}/report` → `Report` (404 se ainda ativa). A rota de turno (Task 10), ao emitir `session_finished`, chama `finish_and_report` antes de fechar o stream.

- [ ] **Step 1: Write failing tests:** `test_scoreboard_correct_wins_over_incorrect`; `test_scoreboard_ignores_unavailable_analyses`; `test_group_corrections_by_kind`; `test_finish_updates_word_progress_for_owner`; `test_finish_does_not_track_progress_for_visitor`; `test_finish_twice_is_idempotent` (segunda chamada: `FakeLLM.calls` não cresce, `correct_count` não muda); `test_report_survives_feedback_failure`; `test_interview_report_includes_assessment`; `test_report_counts_unavailable_turns`; `test_turn_limit_finishes_session_and_report_available`.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_reports.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar `uv run pytest -v`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reports): relatório final com placar e feedback`.

---

### Task 12: Limpeza dos dados da demo

**Files:**
- Create: `backend/src/parlo/jobs/{__init__,cleanup}.py`; Modify: `backend/src/parlo/app.py` (lifespan), `backend/src/parlo/cli.py`
- Test: `backend/tests/test_cleanup.py`

**Interfaces:**
- Produces: `async def purge_expired_visitors(db, now: datetime) -> int` (apaga visitantes com `created_at < now - 24h`; o cascade leva sessões e filhas; `llm_usage` de visitante é mantido com `session_id` anulado, pois o teto diário depende dele: FK `ON DELETE SET NULL`). Loop no lifespan a cada 1h (desligável por `Settings.run_background_jobs`, `False` nos testes). CLI `parlo cleanup`.

- [ ] **Step 1: Write failing tests:** `test_purges_visitors_older_than_24h`; `test_keeps_recent_visitors`; `test_keeps_owner_sessions`; `test_keeps_llm_usage_rows_after_purge`.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_cleanup.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `feat(jobs): limpeza de dados da demo após 24h`.

---

### Task 13: Evals da análise

**Files:**
- Create: `backend/evals/cases.yaml`, `backend/evals/run.py`
- Test: `backend/tests/test_evals_runner.py`

**Interfaces:**
- Consumes: `analysis_system`, `TurnAnalysis`, `normalize_word_usage`, `AnthropicLLM`.
- Produces: `cases.yaml` com 20 casos `{id, level, target_words: [str], user_text, expected_usage: {word: status}, must_flag: [str]}` (`must_flag` = trechos que precisam aparecer em algum `original`). Cobrir: uso correto, uso errado (sentido ou gramática), palavra ausente, frase sem erro (`must_flag: []`), erros de concordância, preposição e tempo verbal. `run.py`: `uv run python -m evals.run --model <id>` imprime por caso e no total: acurácia de `word_usage`, recall de `must_flag` e taxa de falso positivo (correções em frases sem erro); sai com código 0 sempre (é uma medição, não um gate). `score_case(case, analysis) -> CaseScore` é função pura.

- [ ] **Step 1: Write failing tests** para `score_case` com análises montadas à mão: acerto total, palavra errada, `must_flag` ausente, falso positivo.
- [ ] **Step 2:** Rodar `uv run pytest tests/test_evals_runner.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar `cases.yaml` e `run.py`.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5:** Rodar o eval de verdade com o modelo da demo e o do dono (exige chave); colar o resumo em `docs/evals.md` com data e modelos.
- [ ] **Step 6: Commit** `feat(evals): avaliação da análise de turnos`.

---

### Task 14: Base do frontend

**Files:**
- Create: `frontend/` (Vite React TS), `frontend/public/favicon.svg`, `src/styles/tokens.css`, `src/api/{client,sse,types}.ts`, `src/components/Footer.tsx`, `src/pages/{Home,Login,Privacy,Terms,NotFound}.tsx`, `src/App.tsx`
- Test: `frontend/src/api/sse.test.ts`, `frontend/src/pages/Home.test.tsx`

**Interfaces:**
- Consumes: rotas das Tasks 4, 8.
- Produces:
  - `types.ts`: tipos espelhando `SessionOut`, `Report`, eventos SSE (union discriminada por `type`).
  - `client.ts`: `api.get<T>(path)`, `api.post<T>(path, body?)` com `credentials: "include"`, base `import.meta.env.VITE_API_URL`; erro → `ApiError(status, code?)`.
  - `sse.ts`: `async function* streamEvents(path: string, body: unknown, signal?: AbortSignal): AsyncGenerator<TurnEvent>` (POST com fetch, parse incremental de `event:`/`data:` tolerando eventos quebrados entre chunks).
  - Rotas: `/`, `/login`, `/sessions/new`, `/sessions/:id`, `/sessions/:id/report`, `/history`, `/privacidade`, `/termos`, `*`.
  - `tokens.css`: cores neutras + uma cor de destaque que não é roxa, tema claro e escuro via `prefers-color-scheme`, raio de 6px, e `@media (prefers-reduced-motion: reduce)` zerando transições.
  - Home: hero "Pratique conversação em inglês com um tutor de IA que treina vocabulário real", subtítulo dizendo para quem é (brasileiros que querem falar inglês no trabalho, em entrevistas e no dia a dia), botões "Experimentar a demo" (chama `/api/demo/start` e vai para `/sessions/new`) e "Entrar". Rodapé: Privacidade, Termos, crédito do dataset (de `docs/dataset.md`).
  - Privacidade: o que é guardado, que as mensagens vão para a API da Anthropic, que dados da demo somem em 24h, cookies usados. Termos: uso pessoal e de demonstração, sem garantia de correção absoluta das sugestões.

- [ ] **Step 1:** Criar o projeto com Vite (versões estáveis atuais verificadas), instalar React Router, lucide-react, Vitest, Testing Library, ESLint; script `npm run check` = `tsc --noEmit && eslint . && vitest run`.
- [ ] **Step 2: Write failing tests:** `streamEvents parses events split across chunks`; `streamEvents ignores comments and keepalives`; `Home shows hero and demo button`; `Footer links to privacy and terms`.
- [ ] **Step 3:** Rodar `npm run check` (em `frontend/`). Expected: FAIL.
- [ ] **Step 4:** Implementar.
- [ ] **Step 5:** Rodar `npm run check`. Expected: PASS. Conferir que nenhum texto em `src/` contém `—` ou `–` (`rg "[—–]" src`): nenhum resultado.
- [ ] **Step 6: Commit** `feat(frontend): base, home, login e páginas legais`.

---

### Task 15: Frontend, nova sessão e chat

**Files:**
- Create: `src/pages/{NewSession,Chat}.tsx`, `src/components/{CorrectionBlock,TargetWords}.tsx`
- Test: `src/components/CorrectionBlock.test.tsx`, `src/pages/Chat.test.tsx`

**Interfaces:**
- Consumes: `api`, `streamEvents`, tipos (Task 14); rotas das Tasks 10 e 11.
- Produces:
  - NewSession: lista de cenários agrupada em "Prática" e "Entrevista", seletor de nível (Iniciante, Intermediário, Avançado), botão "Começar". Mostra 409 `demo_session_used` e 429 com mensagens claras em pt-BR.
  - Chat: painel `TargetWords` (palavra, IPA, definição; palavras usadas corretamente ganham marcação com ícone `Check` assim que a análise chega, só em practice), lista de mensagens com resposta do tutor aparecendo conforme `tutor_delta`, `CorrectionBlock` abaixo de cada mensagem do usuário em practice (`original` riscado, `suggestion`, `kind` como rótulo, `explanation`; análise `unavailable` mostra "Análise indisponível para esta mensagem"). Contador real "Turno N de L". Botão "Encerrar e ver relatório". Em `error reply_failed`: mensagem "Não consegui responder agora" + botão "Tentar de novo" (chama retry). Em `session_finished`: navega para o relatório. Campo de texto com limite de 2000 caracteres e envio bloqueado enquanto há turno em andamento. Ao recarregar a página, reconstrói o estado a partir de `GET /api/sessions/{id}`; se a última mensagem for do usuário, mostra o botão "Tentar de novo".
  - Em interview, um aviso discreto: "Modo entrevista: as correções aparecem no relatório final."

- [ ] **Step 1: Write failing tests:** `CorrectionBlock renders original, suggestion and explanation`; `CorrectionBlock shows unavailable message`; `Chat appends streamed tutor text` (mock de `streamEvents`); `Chat shows retry button on reply_failed`; `Chat hides corrections in interview mode`; `Chat disables send while turn in progress`.
- [ ] **Step 2:** Rodar `npm run check`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar `npm run check`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): nova sessão e chat com correções`.

---

### Task 16: Frontend, relatório e histórico

**Files:**
- Create: `src/pages/{Report,History}.tsx`, `src/components/Scoreboard.tsx`
- Test: `src/components/Scoreboard.test.tsx`, `src/pages/History.test.tsx`

**Interfaces:**
- Consumes: `Report`, `GET /api/sessions` (Task 10/11).
- Produces: Report com `Scoreboard` (três grupos: "Usou bem", "Usou com erro", "Não usou"; os dois últimos com IPA, definição e exemplo), correções agrupadas por tipo (Gramática, Vocabulário, Naturalidade), pontos de melhoria, avaliação de entrevista quando houver, aviso de turnos sem análise quando `unavailable_turns > 0`, botão "Nova sessão". Para visitante, um aviso de que é uma demo e os dados somem em 24h. History (só dono): lista com cenário, nível, status e data; clicar abre chat (ativa) ou relatório (encerrada); estado vazio "Nenhuma sessão ainda".

- [ ] **Step 1: Write failing tests:** `Scoreboard groups words by status`; `Scoreboard shows definition for missed words`; `History shows empty state`; `History links finished sessions to report`.
- [ ] **Step 2:** Rodar `npm run check`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar `npm run check`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): relatório e histórico`.

---

### Task 17: E2E, CI e README

**Files:**
- Create: `frontend/playwright.config.ts`, `frontend/e2e/flow.spec.ts`, `.github/workflows/ci.yml`, `README.md`, `backend/.env.example`
- Test: `frontend/e2e/flow.spec.ts`

**Interfaces:**
- Consumes: app inteiro com `PARLO_LLM_PROVIDER=fake` (usa `demo_responder`).
- Produces:
  - Playwright sobe o backend (`uv run uvicorn parlo.app:create_app --factory`) com Postgres e um seed mínimo de palavras (fixture `backend/tests/data/words_sample.csv` ampliada para cobrir os 3 níveis dos cenários, ou importação do CSV completo se presente) e o frontend (`vite preview`).
  - `ci.yml`: jobs `backend` (Postgres como service, `uv sync --locked`, ruff, mypy, pytest com `PARLO_TEST_DATABASE_URL`), `frontend` (`npm ci`, `npm run check`, `npm run build`), `e2e` (depois dos dois). Versões de actions e serviços verificadas e fixadas.
  - README (pt-BR, sem travessões): o que é, para quem, stack, arquitetura em um parágrafo, como rodar local (`docker compose up -d`, `parlo import-words --download`, `parlo hash-password`, `.env`), como rodar testes e evals, crédito e licença do dataset, link para a spec.

- [ ] **Step 1: Write failing test** `demo flow: start demo, pick small-talk beginner, send "I is happy", see correction, finish, see report`.
- [ ] **Step 2:** Rodar `npx playwright test`. Expected: FAIL até tudo estar ligado.
- [ ] **Step 3:** Implementar config, seed, workflow e README.
- [ ] **Step 4:** Rodar `npx playwright test`. Expected: PASS. Push num branch e confirmar CI verde no GitHub (o repositório remoto é criado pelo usuário ou com a confirmação dele).
- [ ] **Step 5: Commit** `chore: e2e, CI e README`.

---

### Task 18: Deploy (decisões do usuário)

Este passo cria contas, gera cobrança e publica na internet, então cada ação externa é confirmada com o usuário antes.

**Files:**
- Create: `backend/Dockerfile`, `docs/deploy.md`, config do provedor escolhido

- [ ] **Step 1:** Comparar Fly.io, Render e Railway com preços vigentes para: 1 container pequeno do backend sempre ligado (o job de limpeza e o SSE pedem processo contínuo), Postgres gerenciado pequeno, site estático e domínio próprio. Apresentar a tabela ao usuário com uma recomendação e esperar a escolha.
- [ ] **Step 2:** `Dockerfile` multi-stage com imagem Python 3.15 de tag fixa, `uv sync --locked --no-dev`, `alembic upgrade head` no release, `uvicorn`. Testar local: `docker build` e `docker run` respondendo `/api/health`.
- [ ] **Step 3:** Com o usuário: criar o app no provedor, configurar segredos (`ANTHROPIC_API_KEY`, `PARLO_SECRET_KEY`, `PARLO_OWNER_PASSWORD_HASH`, `PARLO_DEMO_DAILY_BUDGET_USD`, `PARLO_COOKIE_SECURE=true`, `PARLO_TRUST_PROXY=true`, `PARLO_CORS_ORIGINS`), importar as palavras, publicar o frontend e apontar o domínio próprio. Como frontend e API ficam em subdomínios do mesmo domínio, os cookies `SameSite=Lax` funcionam.
- [ ] **Step 4:** Verificar em produção: health, login do dono, fluxo da demo completo, teto da demo (temporariamente com orçamento 0 deve recusar com a mensagem certa) e páginas legais.
- [ ] **Step 5:** Registrar URLs, provedor e procedimento em `docs/deploy.md`. **Commit** `chore: deploy`.
