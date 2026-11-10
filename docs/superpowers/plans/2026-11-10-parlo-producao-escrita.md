# Parlo Módulo 2 (Produção escrita) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sessões de escrita com 6 frases (uma por palavra-alvo) e uma tarefa curta do cenário, cada item corrigido pelo LLM, com uma reescrita opcional e relatório determinístico.

**Architecture:** Reaproveita a tabela `sessions` com uma coluna `kind` e adiciona `writing_items` e `writing_attempts`. Um módulo novo `parlo/writing` (modelos, repositório, prompts, engine, relatório) usa o `open_meter`/`CallMeter` do módulo 1 para custo e teto da demo. As rotas ficam em `api/writing.py`; `finish` e `report` despacham pelo `kind`. No frontend, uma tela nova de escrita e uma variante do relatório.

**Tech Stack:** o mesmo do módulo 1 (FastAPI, SQLAlchemy async, Alembic, Postgres, Pydantic v2, anthropic SDK; Vite, React, TS, Vitest, Playwright). Nenhuma dependência nova.

**Spec:** `docs/superpowers/specs/2026-11-10-parlo-producao-escrita-design.md`

## Global Constraints

- Ferramentas do backend rodam no Docker: `docker compose run --rm backend uv run <cmd>` (Windows App Control bloqueia `.pyd` no venv local). Frontend roda nativo.
- Python 3.15, mypy strict em `src`, ruff; nenhuma dependência nova sem verificar a versão estável atual no registry.
- Antes de mexer em prompts ou chamadas estruturadas, carregar a skill `claude-api`.
- Constantes do spec: 7 itens por sessão (posições 0 a 5 frases, 6 tarefa); no máximo 2 tentativas por item; frase até 300 caracteres; tarefa até 1.500; tentativa `pending` com mais de 2 minutos conta como `failed`; visitante tem no máximo 1 sessão por `kind`; `word_progress` só com a primeira tentativa e só do dono.
- Identificadores em inglês; textos da interface, `explanation` e `comment` em pt-BR; `improved_version` em inglês.
- UI segue o `CLAUDE.md`: ícones `lucide-react`, sem botões pílula, sem travessões, movimento desligado em `prefers-reduced-motion`.
- Códigos de erro novos (sempre `{"detail": {"code": ...}}`): `wrong_session_kind` (409), `no_more_attempts` (409), `attempt_in_progress` (409), `retry_required` (409), `nothing_to_retry` (409), `text_too_long` (422), `item_not_found` (404).

## Review Focus

- Reescrever enquanto a tentativa 1 falhou ou ainda está `pending`: não pode criar a tentativa 2 sobre uma correção que não existe. `failed` → 409 `retry_required`; `pending` recente → 409 `attempt_in_progress`. Teste na Task 4.
- Dois envios simultâneos da mesma tentativa (duplo clique): só um chama o LLM, o outro recebe 409 `attempt_in_progress`. Teste na Task 4.
- Teto da demo atingido no meio da sessão: a tentativa fica salva como `failed`, a resposta é 429 `demo_budget_exhausted` e o `retry` continua recusando até o dia virar. Teste na Task 4.
- Encerrar sessão com itens pulados, com tentativas `failed` ou com reescrita melhor que a primeira: placar usa só as primeiras tentativas `ok`, o resto vira `not_used`; encerrar duas vezes não conta progresso de novo. Teste na Task 5.
- Sessões de conversa antigas depois da migração: continuam abrindo, conversando e gerando relatório (`kind = conversation`). Teste na Task 2.

---

## File Structure

```
backend/
  scenarios.yaml                      + writing_task em cada cenário
  migrations/versions/0004_writing.py
  src/parlo/scenarios/loader.py       + WritingTask
  src/parlo/sessions/models.py        + SessionRow.kind
  src/parlo/sessions/repository.py    create_session(kind=...)
  src/parlo/reports/scoreboard.py     generalizado para listas de word_usage
  src/parlo/reports/generator.py      Report.kind
  src/parlo/writing/{__init__,models,repository,prompts,engine,report}.py
  src/parlo/api/{schemas,sessions,writing}.py
  src/parlo/tutor/engine.py           demo_responder conhece WritingFeedback
  evals/{run.py,writing_cases.yaml}
  tests/test_writing_*.py
frontend/src/
  api/types.ts
  pages/{NewSession,Chat,History,Report,Writing}.tsx (+ testes)
  components/WritingFeedbackBlock.tsx (+ teste)
  e2e/writing.spec.ts
```

---

### Task 1: Tarefas de escrita nos cenários

**Files:**
- Modify: `backend/src/parlo/scenarios/loader.py`, `backend/scenarios.yaml`
- Test: `backend/tests/test_scenarios.py`

**Interfaces:**
- Produces:
  - `Genre = Literal["email", "message", "answer", "paragraph"]`
  - `class WordRange(BaseModel)`: `min: int`, `max: int` (validador: `0 < min < max`).
  - `class WritingTask(BaseModel)` (frozen): `genre: Genre`, `instruction: str`, `words: dict[Level, WordRange]`.
  - `Scenario.writing_task: WritingTask` (obrigatório). O YAML usa a forma de lista `{beginner: [40, 80], ...}`; um `field_validator(mode="before")` converte `[a, b]` em `WordRange`.
  - Validação em `load_scenarios`: `writing_task.words` precisa ter todas as chaves de `scenario.levels`, senão `ValueError` com o id do cenário.

- [ ] **Step 1: Write failing tests:** `test_every_scenario_has_writing_task` (carrega o `scenarios.yaml` real; cada cenário tem `instruction` não vazia e faixa para cada nível de `levels`); `test_writing_task_missing_level_rejected`; `test_word_range_requires_min_below_max`.
- [ ] **Step 2:** `docker compose run --rm backend uv run pytest tests/test_scenarios.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar os modelos e escrever `writing_task` dos 6 cenários com as faixas `beginner [40, 80]`, `intermediate [80, 150]`, `advanced [120, 200]`. Gêneros e instruções (pt-BR, sem travessões): `tech-interview` answer ("Responda por escrito: conte sobre um projeto técnico de que você se orgulha, o problema, a sua decisão e o resultado."); `behavioral-interview` answer (conflito no time, o que você fez e o que aprendeu); `work-meeting` email (follow-up da reunião: decisões, próximos passos e prazos); `travel` message (mensagem ao hotel sobre chegada tarde e um pedido especial); `small-talk` message (mensagem a um amigo contando o seu fim de semana e fazendo um convite); `doctor-visit` message (mensagem à clínica para marcar consulta e descrever os sintomas).
- [ ] **Step 4:** Rodar. Expected: PASS (e o resto da suíte continua verde).
- [ ] **Step 5: Commit** `feat(scenarios): tarefa de escrita por cenário`.

---

### Task 2: Dados da escrita

**Files:**
- Create: `backend/migrations/versions/0004_writing.py`, `backend/src/parlo/writing/{__init__,models,repository}.py`
- Modify: `backend/src/parlo/sessions/models.py`, `backend/src/parlo/sessions/repository.py`
- Test: `backend/tests/test_writing_repository.py`, `backend/tests/test_sessions_repository.py`

**Interfaces:**
- Produces (migração `0004_writing`, `down_revision = "0003_login_failures_and_indexes"`):
  - `sessions.kind TEXT NOT NULL DEFAULT 'conversation'`; `SessionKind = Literal["conversation", "writing"]` em `sessions/models.py`; `SessionRow.kind: Mapped[str]`.
  - `writing_items`: `id SERIAL PK`, `session_id UUID FK sessions ON DELETE CASCADE`, `position INT`, `kind TEXT` (`sentence` | `task`), `word_id INT NULL FK words`; único `(session_id, position)`.
  - `writing_attempts`: `id SERIAL PK`, `item_id INT FK writing_items ON DELETE CASCADE`, `attempt SMALLINT` (CHECK 1 ou 2), `text TEXT`, `status TEXT` (`pending` | `ok` | `failed`), `feedback JSONB NULL`, `created_at`, `updated_at` (ambos `DEFAULT now()`); único `(item_id, attempt)`.
- Produces (`sessions/repository.py`): `create_session(..., kind: SessionKind = "conversation")`. Com `kind="writing"`, cria também os 7 itens: posições 0 a 5 `sentence` com os `word_ids` na ordem recebida, posição 6 `task` com `word_id` nulo, no mesmo commit.
- Produces (`writing/models.py`): `WritingItem`, `WritingAttempt` (ORM); `ItemKind = Literal["sentence", "task"]`; `AttemptStatus = Literal["pending", "ok", "failed"]`; `PENDING_STALE_AFTER = timedelta(minutes=2)`.
- Produces (`writing/repository.py`, todas `async`, recebem `db: AsyncSession`):
  - `list_items(db, session_id) -> list[WritingItem]` (ordem por `position`, com `attempts` carregadas em ordem).
  - `get_item(db, session_id, position) -> WritingItem | None`.
  - `insert_attempt(db, item_id, attempt: int, text: str) -> WritingAttempt | None`: `INSERT ... ON CONFLICT DO NOTHING RETURNING`; `None` quando a tentativa já existe.
  - `complete_attempt(db, attempt_id, *, status: Literal["ok", "failed"], feedback: dict | None) -> None` (atualiza `updated_at`).
  - `claim_retry(db, attempt_id, now: datetime) -> bool`: `UPDATE ... SET status='pending', updated_at=now WHERE id=:id AND (status='failed' OR (status='pending' AND updated_at < now - PENDING_STALE_AFTER))`; `True` se uma linha mudou.
  - `effective_status(attempt, now) -> AttemptStatus`: `pending` mais antigo que `PENDING_STALE_AFTER` vira `failed`.

- [ ] **Step 1: Write failing tests:** `test_create_writing_session_creates_seven_items` (posições 0 a 6; 0 a 5 com os `word_ids` na ordem; 6 é `task` sem palavra); `test_conversation_session_has_no_items_and_kind_conversation`; `test_insert_attempt_twice_returns_none`; `test_attempt_number_outside_1_2_rejected` (`IntegrityError`); `test_claim_retry_only_failed_or_stale_pending` (`ok` → False; `pending` de 1 min → False; `pending` de 3 min → True; `failed` → True); `test_effective_status_marks_stale_pending_failed`; `test_deleting_session_cascades_to_items_and_attempts`. Em `test_sessions_repository.py`: `test_existing_rows_default_to_conversation` (insere uma sessão com SQL puro sem `kind` e lê `conversation`).
- [ ] **Step 2:** Rodar os dois arquivos. Expected: FAIL.
- [ ] **Step 3:** Implementar migração, modelos e repositório.
- [ ] **Step 4:** Rodar a suíte inteira. Expected: PASS.
- [ ] **Step 5: Commit** `feat(writing): tabelas e repositório da escrita`.

---

### Task 3: Correção pelo LLM

**Files:**
- Create: `backend/src/parlo/writing/prompts.py`, `backend/src/parlo/writing/engine.py`
- Modify: `backend/src/parlo/tutor/engine.py` (`demo_responder`)
- Test: `backend/tests/test_writing_engine.py`

**Interfaces:**
- Consumes: `open_meter`, `CallMeter.structured` (`tutor/spend.py`); `Correction`, `WordUsage`, `normalize_word_usage` (`tutor/analysis.py`); `TutorDeps` (`tutor/engine.py`); Task 1 e Task 2.
- Produces (`writing/engine.py`):
  - `class WritingFeedback(BaseModel)`: `verdict: Literal["correct", "needs_work"]`, `corrections: list[Correction]`, `word_usage: list[WordUsage]`, `improved_version: str`, `comment: str`.
  - `WRITING_FEEDBACK_MAX_TOKENS = 1024`; `SENTENCE_MAX_CHARS = 300`; `TASK_MAX_CHARS = 1500`.
  - `async def evaluate_attempt(deps: TutorDeps, session: SessionRow, item: WritingItem, attempt: WritingAttempt, previous: WritingAttempt | None) -> WritingAttempt`: chama o LLM, grava `ok` com o feedback (word_usage normalizado para `[{word_id, status}]` só com as palavras avaliadas no item) ou `failed`, e devolve a tentativa atualizada. JSON inválido (`LLMInvalidOutput`): mais uma chamada; falhando de novo, `failed`. `LLMError`: `failed`. `HTTPException` do medidor (teto da demo): grava `failed` e relança.
  - Palavras avaliadas: frase → só `item.word_id`; tarefa → as 6 palavras da sessão.
- Produces (`writing/prompts.py`):
  - `writing_system(scenario: Scenario, level: Level, item_kind: ItemKind) -> SystemPrompt`: `stable` com o papel (corretor de escrita para brasileiros), as regras do schema, a regra de rótulo de `word_usage` do módulo 1 (erro na própria palavra-alvo → `used_incorrectly`), idioma de cada campo e, na tarefa, a instrução do cenário e a faixa de palavras do nível; `volatile` vazio.
  - `writing_messages(target_words: list[str], text: str, previous: tuple[str, WritingFeedback] | None) -> list[ChatMessage]`: uma mensagem `user` com o formato fixo abaixo (o `demo_responder` depende dele):

    ```
    Target words: <w1>, <w2>
    [Previous attempt:
    <texto anterior>
    Previous feedback:
    <json do feedback anterior>]
    Text:
    <texto>
    ```

    Com `previous`, o prompt pede que `comment` diga o que melhorou e o que ainda falta.
- Produces (`demo_responder`): para `WritingFeedback`, lê `Target words:` e `Text:` da última mensagem; aplica a mesma regra de correção determinística já usada para `TurnAnalysis`; `verdict = "needs_work"` se houver correções, senão `"correct"`; `word_usage` = `used_correctly` para cada palavra-alvo presente no texto (sem diferenciar maiúsculas), `not_used` para as outras; `improved_version` = texto com as sugestões aplicadas; `comment = "Correção automática da demonstração."`.

- [ ] **Step 1: Write failing tests** (LLM Fake com `structured_responses` roteirizadas): `test_sentence_feedback_saved_ok_with_only_item_word`; `test_task_feedback_evaluates_all_six_words`; `test_unknown_words_in_feedback_dropped_and_missing_become_not_used`; `test_invalid_output_retried_once_then_ok`; `test_invalid_output_twice_marks_failed`; `test_llm_error_marks_failed`; `test_demo_budget_refusal_marks_failed_and_raises_429`; `test_second_attempt_prompt_includes_previous_text_and_feedback` (inspeciona `FakeLLM.calls`); `test_task_prompt_includes_instruction_and_level_range`; `test_usage_recorded_in_llm_usage`; `test_demo_responder_returns_valid_writing_feedback`.
- [ ] **Step 2:** `uv run pytest tests/test_writing_engine.py -v`. Expected: FAIL.
- [ ] **Step 3:** Carregar a skill `claude-api`; implementar prompts, engine e `demo_responder`.
- [ ] **Step 4:** Rodar a suíte inteira. Expected: PASS.
- [ ] **Step 5: Commit** `feat(writing): correção das tentativas pelo LLM`.

---

### Task 4: Rotas da escrita

**Files:**
- Create: `backend/src/parlo/api/writing.py`
- Modify: `backend/src/parlo/api/schemas.py`, `backend/src/parlo/api/sessions.py`, `backend/src/parlo/app.py`
- Test: `backend/tests/test_api_writing.py`, `backend/tests/test_api_sessions.py`

**Interfaces:**
- Consumes: Tasks 1 a 3; `_owned_session`, `_conflict`, `_not_found` de `api/sessions.py` (mover para um `api/common.py` se o import cruzado ficar circular).
- Produces (schemas):
  - `CreateSessionIn.kind: SessionKind = "conversation"`; `SessionOut.kind: SessionKind`; `SessionSummaryOut.kind: SessionKind`.
  - `WritingFeedbackOut`: igual a `WritingFeedback`, com `word_usage: list[{word: str, status}]`.
  - `AttemptOut`: `attempt: int`, `text: str`, `status: AttemptStatus` (efetivo), `feedback: WritingFeedbackOut | None`.
  - `WritingWordOut(TargetWordOut)`: `+ example: str` (primeiro exemplo do dataset ou `""`).
  - `WritingItemOut`: `position: int`, `kind: ItemKind`, `word: WritingWordOut | None`, `attempts: list[AttemptOut]`.
  - `WritingTaskOut`: `genre`, `instruction`, `min_words: int`, `max_words: int` (faixa do nível da sessão).
  - `SessionDetailOut`: `+ items: list[WritingItemOut]` (vazio na conversa), `+ writing_task: WritingTaskOut | None`.
  - `AttemptIn`: `text: str` (`max_length=TASK_MAX_CHARS`, mesmo validador de texto vazio do `TurnIn`).
- Produces (rotas):
  - `POST /api/sessions`: aceita `kind`. Visitante: 409 `demo_session_used` só se já tiver sessão do mesmo `kind`.
  - `POST /api/sessions/{id}/items/{position}/attempts` → 201 `AttemptOut` (também quando o status final é `failed`). Ordem das checagens: sessão do ator (404) → `kind == writing` (409 `wrong_session_kind`) → não encerrada (409 `session_finished`) → item existe (404 `item_not_found`) → tamanho por tipo (frase > 300: 422 `text_too_long`) → número da tentativa: sem tentativas → 1; tentativa 1 `ok` sem tentativa 2 → 2; tentativa 1 `failed` → 409 `retry_required`; tentativa 1 `pending` → 409 `attempt_in_progress`; já existem 2 → 409 `no_more_attempts` → `insert_attempt` (`None` → 409 `attempt_in_progress`) → fecha a sessão do banco da requisição → `evaluate_attempt`.
  - `POST /api/sessions/{id}/items/{position}/attempts/retry` → 200 `AttemptOut` da última tentativa; 409 `nothing_to_retry` quando `claim_retry` devolve `False`.
  - `POST /api/sessions/{id}/turns` e `/turns/retry`: 409 `wrong_session_kind` em sessão de escrita, checado antes de pegar a trava de turno.
  - `GET /api/sessions/{id}`: preenche `items` e `writing_task` na escrita.

- [ ] **Step 1: Write failing tests** (`test_api_writing.py`, com LLM Fake): `test_create_writing_session_returns_kind_and_seven_items`; `test_first_and_second_attempt`; `test_third_attempt_409_no_more_attempts`; `test_rewrite_after_failed_first_attempt_409_retry_required`; `test_rewrite_while_first_pending_409_attempt_in_progress`; `test_concurrent_duplicate_attempts_only_one_calls_llm` (`asyncio.gather` de dois POST com `GatedLLM`; um 201, um 409; `len(llm.calls) == 1`); `test_retry_failed_attempt_then_ok`; `test_retry_ok_attempt_409_nothing_to_retry`; `test_stale_pending_shown_failed_and_retryable`; `test_sentence_over_300_chars_422_text_too_long`; `test_task_accepts_1500_chars_and_rejects_1501`; `test_blank_text_422`; `test_attempt_on_finished_session_409`; `test_attempt_on_conversation_session_409_wrong_session_kind`; `test_unknown_position_404_item_not_found`; `test_other_visitor_session_404`; `test_visitor_can_have_one_session_per_kind` (conversa 201, escrita 201, segunda escrita 409); `test_demo_budget_exhausted_mid_session_429_and_retry_still_refused`. Em `test_api_sessions.py`: `test_turn_on_writing_session_409_wrong_session_kind`; `test_conversation_flow_still_works_with_kind_default`.
- [ ] **Step 2:** Rodar os dois arquivos. Expected: FAIL.
- [ ] **Step 3:** Implementar schemas e rotas; registrar o router em `app.py`.
- [ ] **Step 4:** Rodar a suíte inteira, `ruff check .` e `mypy src`. Expected: PASS e sem erros.
- [ ] **Step 5: Commit** `feat(api): rotas das sessões de escrita`.

---

### Task 5: Relatório da escrita

**Files:**
- Create: `backend/src/parlo/writing/report.py`
- Modify: `backend/src/parlo/reports/scoreboard.py`, `backend/src/parlo/reports/generator.py`, `backend/src/parlo/api/sessions.py`
- Test: `backend/tests/test_writing_report.py`, `backend/tests/test_reports.py`

**Interfaces:**
- Produces (`scoreboard.py`, refatoração sem mudar o comportamento da conversa):
  - `compute_scoreboard(word_ids: list[int], usages: Iterable[list[dict[str, Any]]]) -> dict[int, WordStatus]`
  - `group_corrections(corrections: Iterable[list[dict[str, Any]]]) -> dict[str, list[Correction]]`
  - O `generator.py` da conversa passa só as análises `ok` (`[a.word_usage for a in analyses if a.status == "ok"]`).
- Produces (`generator.py`): `Report.kind: Literal["conversation"] = "conversation"`.
- Produces (`writing/report.py`):
  - `class WritingTaskResult(BaseModel)`: `instruction: str`, `attempts: list[AttemptOut]`.
  - `class WritingReport(BaseModel)`: `kind: Literal["writing"] = "writing"`, `session_id`, `scenario: str`, `scoreboard: list[ScoreboardEntry]`, `corrections_by_kind`, `task: WritingTaskResult`, `items_without_feedback: int` (itens sem nenhuma tentativa `ok`).
  - `async def finish_writing_and_report(deps: TutorDeps, session_id: UUID) -> WritingReport`: mesma trava de linha e idempotência de `finish_and_report`. O placar usa o `word_usage` só das tentativas 1 com status `ok` de todos os itens. As correções agrupadas usam todas as tentativas `ok`. `finish_session(db, id, {}, commit=False)`; dono: `apply_word_progress(db, board, commit=False)`; um commit.
  - O `GET /report` mantém a regra atual: sessão não encerrada → 404 `report_not_ready`; encerrada → `finish_writing_and_report` (idempotente, devolve o salvo).
- Produces (rotas): `POST /finish` e `GET /report` devolvem `Report | WritingReport` conforme `session.kind`.

- [ ] **Step 1: Write failing tests:** `test_scoreboard_uses_only_first_attempts` (tentativa 1 `used_incorrectly`, tentativa 2 `used_correctly` → `used_incorrectly`); `test_skipped_and_failed_items_count_not_used`; `test_task_usage_counts_toward_scoreboard` (palavra errada na frase e certa na tarefa → `used_correctly`); `test_items_without_feedback_counted`; `test_finish_twice_applies_progress_once`; `test_visitor_finish_does_not_touch_word_progress`; `test_report_route_returns_writing_variant`; em `test_reports.py` os testes atuais continuam passando após a refatoração.
- [ ] **Step 2:** Rodar os dois arquivos. Expected: FAIL nos novos.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Rodar a suíte inteira. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reports): relatório das sessões de escrita`.

---

### Task 6: Evals da escrita

**Files:**
- Create: `backend/evals/writing_cases.yaml`
- Modify: `backend/evals/run.py`, `docs/evals.md`
- Test: `backend/tests/test_evals_runner.py`

**Interfaces:**
- Produces: caso de escrita = `id`, `level`, `scenario_id`, `item_kind` (`sentence` | `task`), `target_words`, `text`, `expected_verdict`, `expected_usage` (`{palavra: status}`), `must_flag` (trechos que precisam aparecer em algum `original`). CLI: `python -m evals.run --model <id> --suite writing` (`--suite` padrão `conversation`). Métricas: acerto do veredito, acerto do uso por palavra, cobertura de `must_flag`.
- Pelo menos 12 casos: 4 frases corretas, 4 frases com erro na palavra-alvo, 2 tarefas corretas, 2 tarefas com erro em outro ponto e uso certo das palavras (regra de rótulo da Task 3).

- [ ] **Step 1: Write failing tests:** `test_writing_cases_file_is_valid` (todos os campos, `target_words` cobertos por `expected_usage`); `test_score_writing_case_counts_verdict_and_usage` (com um `WritingFeedback` montado à mão).
- [ ] **Step 2:** Rodar. Expected: FAIL.
- [ ] **Step 3:** Implementar e documentar o comando em `docs/evals.md`.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `test(evals): casos de avaliação da escrita`.

---

### Task 7: Frontend, tipos, modo na nova sessão e histórico

**Files:**
- Modify: `frontend/src/api/types.ts`, `frontend/src/pages/{NewSession,Chat,History}.tsx`, `frontend/src/App.tsx`
- Test: `frontend/src/pages/{NewSession,History,Chat}.test.tsx`

**Interfaces:**
- Produces (`types.ts`): `SessionKind`, `ItemKind`, `AttemptStatus`, `WritingFeedback`, `Attempt`, `WritingWord`, `WritingItem`, `WritingTask`, `WritingReport`, espelhando os schemas da Task 4 e 5; `SessionOut.kind`, `SessionDetail.items`, `SessionDetail.writing_task`, `SessionSummary.kind`; `Report.kind: "conversation"`; `AnyReport = Report | WritingReport`.
- Produces (rotas): `/sessions/:id/writing` → `Writing` (Task 8).
- Nova sessão: grupo de rádio "Modo" com "Conversa" (padrão) e "Escrita"; envia `kind`; navega para `/sessions/:id` ou `/sessions/:id/writing`.
- Chat: se `detail.kind === "writing"`, `navigate(..., { replace: true })` para a tela de escrita.
- Histórico: rótulo "Conversa" ou "Escrita" em cada linha; link para a tela certa.

- [ ] **Step 1: Write failing tests:** `NewSession` envia `kind: "writing"` e navega para `/writing`; `NewSession` usa `conversation` por padrão; `History` mostra o rótulo do modo e o link certo; `Chat` redireciona sessão de escrita.
- [ ] **Step 2:** `npx vitest run src/pages`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** `npm run check`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): modo escrita na nova sessão e no histórico`.

---

### Task 8: Frontend, tela de escrita

**Files:**
- Create: `frontend/src/pages/Writing.tsx`, `frontend/src/components/WritingFeedbackBlock.tsx`
- Test: `frontend/src/pages/Writing.test.tsx`, `frontend/src/components/WritingFeedbackBlock.test.tsx`

**Interfaces:**
- Consumes: tipos da Task 7; `CorrectionBlock`, `DemoNotice`; `api.get`/`api.post`.
- `WritingFeedbackBlock({ attempt }: { attempt: Attempt })`: veredito ("Correto" ou "Precisa de ajuste", com ícone `CheckCircle2` ou `AlertCircle`), `CorrectionBlock` com as correções, "Versão melhorada" e o comentário. `pending` → "Corrigindo..."; `failed` → mensagem de erro (o botão fica na página).
- `Writing`: carrega `GET /api/sessions/:id`; item atual = primeiro sem tentativa `ok` (ou o escolhido pela navegação); indicador "Item 3 de 7".
  - Frase: palavra, IPA, definição, exemplo. Tarefa: instrução, "Entre X e Y palavras", as 6 palavras e um contador de palavras do texto digitado.
  - Limite de caracteres no `textarea` (300 ou 1.500) com contador.
  - Ações: "Enviar"; depois da correção da tentativa 1, "Reescrever" (abre o campo com o texto anterior) e "Próximo"; "Pular" antes do envio; "Tentar de novo" quando a última tentativa for `failed` (chama a rota `retry`); "Encerrar e ver relatório" sempre visível (POST `finish` e navega para o relatório).
  - Erros da API em pt-BR por código: `demo_budget_exhausted`, `demo_session_limit`, `session_finished`, `attempt_in_progress`, `text_too_long`.
  - Sessão encerrada: redireciona para o relatório. Sessão de conversa: redireciona para `/sessions/:id`.

- [ ] **Step 1: Write failing tests:** sessão de conversa redireciona para o chat; envia frase e mostra a correção; "Reescrever" envia a tentativa 2 e some depois dela; "Pular" avança sem chamar a API; tarefa mostra instrução e contador de palavras ("12 palavras"); `failed` mostra "Tentar de novo" e chama `/retry`; erro `demo_budget_exhausted` mostra a mensagem certa; "Encerrar" chama `finish` e navega; `WritingFeedbackBlock` para `pending`, `failed`, `correct` e `needs_work`.
- [ ] **Step 2:** `npx vitest run src/pages/Writing.test.tsx src/components/WritingFeedbackBlock.test.tsx`. Expected: FAIL.
- [ ] **Step 3:** Implementar, seguindo as regras de UI e os tokens de `styles/tokens.css`.
- [ ] **Step 4:** `npm run check`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): tela de escrita`.

---

### Task 9: Frontend, relatório da escrita

**Files:**
- Modify: `frontend/src/pages/Report.tsx`
- Test: `frontend/src/pages/Report.test.tsx`

**Interfaces:**
- `Report` lê `AnyReport` e escolhe a variante por `kind`. Variante de escrita: `Scoreboard`, erros agrupados (mesmo componente da conversa), seção "Tarefa" com a instrução e cada tentativa em `WritingFeedbackBlock`, e aviso "N itens ficaram sem correção" quando `items_without_feedback > 0`. Link "Nova sessão de escrita".

- [ ] **Step 1: Write failing tests:** variante de escrita renderiza placar, tarefa e aviso de itens sem correção; variante de conversa continua igual (testes atuais).
- [ ] **Step 2:** Rodar. Expected: FAIL nos novos.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** `npm run check`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): relatório da escrita`.

---

### Task 10: E2E e documentação

**Files:**
- Create: `frontend/e2e/writing.spec.ts`
- Modify: `README.md`, `frontend/src/pages/Home.tsx` (menção ao modo escrita no texto, sem números inventados)
- Test: o próprio e2e

**Interfaces:**
- Consumes: backend do e2e (`docker compose --profile e2e up -d api`, provider fake).

- [ ] **Step 1: Write the e2e:** entrar como visitante da demo, criar sessão de escrita, enviar uma frase, reescrever, pular uma frase, enviar a tarefa, encerrar e ver o placar e a seção "Tarefa" no relatório.
- [ ] **Step 2:** Rodar `npx playwright test`. Expected: FAIL antes das Tasks 7 a 9 estarem prontas, PASS depois.
- [ ] **Step 3:** Atualizar README (módulo 2, como rodar os evals da escrita) e a home.
- [ ] **Step 4:** Rodar backend (`pytest`, `ruff check .`, `mypy src`), frontend (`npm run check`, `npm run build`) e e2e. Expected: tudo verde.
- [ ] **Step 5: Commit** `test(e2e): fluxo completo da escrita` e `docs: módulo 2 no README`.
