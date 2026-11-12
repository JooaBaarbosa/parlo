# Parlo Módulo 3 (Leitura) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Área pública de leitura com livros em domínio público do Project Gutenberg, em que passar o mouse (ou tocar) numa palavra mostra o significado no contexto, em português, pré-calculado na importação.

**Architecture:** Um módulo novo `parlo/reading` no backend: catálogo versionado (`readings.yaml`), download e limpeza do texto do Gutenberg, divisão em páginas, glossário por página gerado pelo LLM num comando de CLI e duas rotas públicas só de leitura. No frontend, uma lista de livros e uma página de leitura com tooltip; a regra de normalização de palavras é a mesma nos dois lados, testada com o mesmo arquivo de casos. Ler nunca chama o LLM.

**Tech Stack:** o mesmo dos módulos 1 e 2 (FastAPI, SQLAlchemy async, Alembic, Postgres, Pydantic v2, `httpx2` para o download, anthropic SDK via `LLMClient`; Vite, React, TS, Vitest, Playwright). Nenhuma dependência nova.

**Spec:** `docs/superpowers/specs/2026-11-10-parlo-leitura-design.md`

## Global Constraints

- Ferramentas do backend rodam no Docker (`docker compose run --rm backend uv run <cmd>`); o frontend roda nativo. O Playwright roda na imagem `mcr.microsoft.com/playwright:v1.65.0-noble` com `--network container:<container da api>` (o Windows bloqueia o navegador nativo).
- Python 3.15, mypy strict em `src`, ruff; frontend com `npm run check` (`tsc -b`, eslint, vitest) e `npm run build`.
- Antes de escrever o prompt do glossário, carregar a skill `claude-api`.
- Testes nunca acessam a rede: textos do Gutenberg vêm de arquivos pequenos em `backend/tests/data/readings/`.
- Valores do spec: páginas de cerca de 400 palavras, sempre em fronteira de parágrafo; pausa de 2 segundos entre downloads; `meaning_pt` com até 60 caracteres; `Cache-Control` público de 1 hora nas rotas de leitura; modelo do glossário `PARLO_GLOSS_MODEL`, padrão igual ao modelo da demo (`claude-haiku-5-5`).
- Crédito em toda página: autor, título e "Fonte: Project Gutenberg" com link para `https://www.gutenberg.org/ebooks/{gutenberg_id}`.
- Identificadores em inglês; textos de interface, `pos` e `meaning_pt` em pt-BR; sem travessões (— ou –) na interface e na documentação pública; ícones `lucide-react`; sem botões pílula; movimento só funcional e desligado em `prefers-reduced-motion`.
- Desvio deliberado da spec 4.3: o arquivo de casos de normalização fica em `backend/tests/data/word-normalization-cases.json` (o container do backend só monta `backend/`); o teste do frontend lê esse mesmo arquivo pelo caminho relativo.

## Review Focus

- Palavra com apóstrofo tipográfico, hífen ou maiúscula no início da frase ("Don’t", "well-known", "The"): o tooltip aparece igual ao da forma normalizada. Teste nas Tasks 1 e 6 (mesmo arquivo de casos).
- Reimportar um livro cujo texto mudou ou com `max_sections` menor: páginas antigas somem, páginas alteradas perdem o glossário, páginas iguais mantêm. Teste na Task 2.
- LLM devolve formas que não estão na página, devolve `meaning_pt` com mais de 60 caracteres ou deixa formas de fora: entradas extras são descartadas, a longa é cortada em 60, as faltantes ficam sem glossário. Teste na Task 3.
- Página fora do intervalo (0, maior que o total, livro inexistente): 404, nunca 500. Teste na Task 4.
- `localStorage` indisponível (modo privado ou bloqueado): a leitura funciona sem "Continuar". Teste na Task 6.

---

## File Structure

```
backend/
  readings.yaml                               catálogo dos 9 livros
  migrations/versions/0005_reading.py
  src/parlo/config.py                          + readings_path, gloss_model
  src/parlo/reading/{__init__,words,gutenberg,paging,catalog,models,repository,importer,glossary}.py
  src/parlo/api/readings.py
  src/parlo/cli.py                             + import-readings, gloss-readings
  src/parlo/tutor/engine.py                    demo_responder conhece PageGlossary
  evals/{run.py,gloss_cases.yaml}
  tests/data/word-normalization-cases.json
  tests/data/readings/{readings.yaml,pg90001.txt,pg90002.txt}
  tests/test_reading_*.py
frontend/src/
  reading/normalize.ts (+ teste)
  api/types.ts
  pages/{Readings,Reader}.tsx (+ testes)
  components/GlossWord.tsx (+ teste)
  App.tsx, pages/Terms.tsx
frontend/e2e/reading.spec.ts
docker-compose.yml, .github/workflows/ci.yml, README.md
```

---

### Task 1: Texto do Gutenberg, páginas e normalização

**Files:**
- Create: `backend/src/parlo/reading/{__init__,words,gutenberg,paging}.py`, `backend/tests/data/word-normalization-cases.json`, `backend/tests/data/readings/pg90001.txt`
- Test: `backend/tests/test_reading_text.py`

**Interfaces:**
- Produces (`reading/words.py`):
  - `WORD_PATTERN`: regex de palavra `[^\W\d_]+(?:['’-][^\W\d_]+)*` (letras Unicode, apóstrofo ou hífen só no meio).
  - `normalize(word: str) -> str`: minúsculas e `’` vira `'`.
  - `iter_words(text: str) -> Iterator[str]`: palavras de `text`, na ordem, já normalizadas.
  - `FUNCTION_WORDS: frozenset[str]`: cerca de 150 palavras funcionais em inglês (artigos, preposições, pronomes, auxiliares, conjunções), já normalizadas.
  - `glossable_forms(text: str) -> list[str]`: formas distintas de `text` fora de `FUNCTION_WORDS`, na ordem da primeira ocorrência.
- Produces (`reading/gutenberg.py`):
  - `class GutenbergFormatError(ValueError)`.
  - `header_title(raw: str) -> str`: valor da linha `Title:` do cabeçalho.
  - `strip_boilerplate(raw: str) -> str`: só o que está entre a linha `*** START OF` e a linha `*** END OF` (as duas excluídas); sem marcadores → `GutenbergFormatError`.
- Produces (`reading/paging.py`):
  - `@dataclass(frozen=True) Section`: `title: str`, `paragraphs: list[str]`.
  - `split_sections(body: str, pattern: str, max_sections: int) -> list[Section]`: o título é a linha que casa com `pattern` (regex multiline); o texto vai até o próximo título; o texto antes do primeiro título é descartado; nenhum título → `GutenbergFormatError`.
  - `paragraphs(text: str) -> list[str]`: separa por linha em branco e junta as quebras internas com espaço.
  - `paginate(paragraphs: list[str], target_words: int = 400) -> list[list[str]]`: acumula parágrafos até chegar a `target_words`; nunca divide parágrafo; um parágrafo maior que o alvo vira uma página sozinho.
- Arquivo de casos: lista de `{"text": str, "words": list[str]}` com pelo menos estes: `"Don’t stop."` → `["don't", "stop"]`; `"A well-known man"` → `["a", "well-known", "man"]`; `"The THE the"` → `["the", "the", "the"]`; `"in 1865, 42 cats"` → `["in", "cats"]`; `"naïve café"` → `["naïve", "café"]`; `"end--start"` → `["end", "start"]`; `"'quoted'"` → `["quoted"]`.

- [ ] **Step 1: Write failing tests:** `test_normalization_cases` (para cada caso, `list(iter_words(text)) == words`); `test_glossable_forms_skip_function_words_and_repeats` (`"The cat and the cat sat"` → `["cat", "sat"]`); `test_strip_boilerplate_keeps_only_body`; `test_strip_boilerplate_without_markers_raises`; `test_header_title`; `test_split_sections_uses_pattern_and_limit` (o arquivo `pg90001.txt` tem 3 capítulos `CHAPTER I.` a `CHAPTER III.`; com `max_sections=2` voltam 2 com os títulos certos); `test_split_sections_without_match_raises`; `test_paragraphs_join_hard_wrapped_lines`; `test_paginate_respects_target_and_paragraph_boundaries` (parágrafos de 150 palavras → páginas de 3 parágrafos, a última com o resto); `test_paginate_long_paragraph_alone` (um de 900 palavras vira uma página).
- [ ] **Step 2:** `uv run pytest tests/test_reading_text.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar. `pg90001.txt` imita o formato real: cabeçalho com `Title:` e `Author:`, linhas `*** START OF THE PROJECT GUTENBERG EBOOK ... ***` e `*** END OF ...`, texto quebrado em cerca de 70 colunas.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reading): texto do Gutenberg, páginas e normalização`.

---

### Task 2: Catálogo, tabelas e importação

**Files:**
- Create: `backend/readings.yaml`, `backend/migrations/versions/0005_reading.py`, `backend/src/parlo/reading/{catalog,models,repository,importer}.py`, `backend/tests/data/readings/{readings.yaml,pg90002.txt}`
- Modify: `backend/src/parlo/config.py`, `backend/src/parlo/cli.py`, `backend/Dockerfile` (copiar `readings.yaml` e definir `PARLO_READINGS_PATH=/app/readings.yaml`)
- Test: `backend/tests/test_reading_import.py`

**Interfaces:**
- Consumes: Task 1.
- Produces (`catalog.py`): `class BookEntry(BaseModel)` (frozen): `id`, `gutenberg_id: int`, `title`, `author`, `level: Level`, `section_pattern: str` (validado com `re.compile`), `max_sections: int` (> 0); `load_catalog(path: Path) -> list[BookEntry]` (ids repetidos → `ValueError`).
- Produces (`config.py`): `readings_path: Path` (padrão `backend/readings.yaml`, mesmo esquema de `scenarios_path`); `gloss_model: str = "claude-haiku-5-5"`.
- Produces (migração `0005_reading`, `down_revision = "0004_writing"`), conforme spec 5:
  - `reading_books`: `id TEXT PK`, `gutenberg_id INT`, `title`, `author`, `level`.
  - `reading_pages`: `id SERIAL PK`, `book_id FK ON DELETE CASCADE`, `section INT`, `page INT`, `section_title TEXT`, `text TEXT` (parágrafos separados por `\n\n`), `content_hash TEXT` (sha256 de `text`); único `(book_id, section, page)`.
  - `reading_glosses`: `page_id FK ON DELETE CASCADE`, `form`, `lemma`, `pos`, `meaning_pt`, `word_id INT NULL FK words`; PK `(page_id, form)`.
- Produces (`importer.py`):
  - `async def fetch_book(client: httpx2.AsyncClient, gutenberg_id: int) -> str`: GET `https://www.gutenberg.org/cache/epub/{id}/pg{id}.txt` com User-Agent `Parlo/0.1 (estudo pessoal de ingles)`; status diferente de 200 → `httpx2.HTTPStatusError`.
  - `async def import_book(db, entry: BookEntry, raw: str) -> ImportResult`: confere `header_title(raw)` começa com `entry.title` (sem diferenciar maiúsculas), senão `GutenbergFormatError`; upsert do livro; páginas numeradas a partir de 0 dentro de cada seção (seções a partir de 0); página nova ou com `content_hash` diferente → grava o texto e apaga os glossários dela; páginas do livro que não existem mais → apagadas. `ImportResult`: `pages: int`, `changed: int`, `removed: int`.
  - `async def import_catalog(db, entries, *, source_dir: Path | None, client, sleep=asyncio.sleep) -> dict[str, ImportResult | Exception]`: com `source_dir`, lê `pg{id}.txt` dali, sem rede e sem pausa; senão baixa com pausa de 2 s entre livros. Erro num livro não para os outros.
- Produces (CLI): `parlo import-readings [--catalog PATH] [--source-dir DIR]`; imprime uma linha por livro (`alice: 9 páginas (9 novas ou alteradas, 0 removidas)` ou `alice: ERRO <mensagem>`); termina com código 1 se algum livro falhar.
- Produces (`repository.py`): `list_books(db) -> list[tuple[ReadingBook, int]]` (livro e total de páginas, ordenado por nível e título); `get_page(db, book_id, n: int) -> tuple[ReadingPage, int] | None` (n contado de 1 na ordem `(section, page)`; devolve a página e o total); `list_glosses(db, page_id) -> list[tuple[ReadingGloss, Word | None]]`; `pages_without_glossary(db) -> list[ReadingPage]`.
- `backend/readings.yaml`: os 9 livros da tabela da spec 3, com `max_sections` 3 e o `section_pattern` de cada um conferido contra o texto real.

- [ ] **Step 1: Write failing tests:** `test_load_catalog_rejects_duplicate_and_bad_pattern`; `test_real_catalog_has_nine_books_three_per_level`; `test_import_book_creates_pages_in_order`; `test_import_title_mismatch_rejected`; `test_reimport_same_text_keeps_glosses` (glossário de teste inserido à mão continua); `test_reimport_changed_page_drops_its_glosses_only`; `test_reimport_with_fewer_sections_removes_old_pages`; `test_import_catalog_continues_after_failure` (um livro com título errado, outro certo); `test_fetch_book_uses_user_agent_and_url` (com `httpx2.MockTransport`); `test_import_catalog_from_source_dir_never_sleeps`; `test_get_page_numbering_and_total`; `test_get_page_out_of_range_is_none`.
- [ ] **Step 2:** `uv run pytest tests/test_reading_import.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar. Se o `httpx2` não tiver `MockTransport`, injetar o cliente como um callable `fetch(url, headers) -> str` e testar com um fake.
- [ ] **Step 4:** Rodar a suíte inteira. Expected: PASS.
- [ ] **Step 5: Conferir o catálogo real (precisa de rede, não vai para os testes):** `docker compose run --rm backend uv run alembic upgrade head` e `docker compose run --rm backend uv run parlo import-readings`. Expected: os 9 livros sem erro, cada um com 3 seções e títulos de seção coerentes. Ajustar os `section_pattern` até passar e registrar a saída no relatório.
- [ ] **Step 6: Commit** `feat(reading): catálogo, tabelas e importação dos livros`.

---

### Task 3: Glossário pelo LLM

**Files:**
- Create: `backend/src/parlo/reading/glossary.py`
- Modify: `backend/src/parlo/cli.py`, `backend/src/parlo/tutor/engine.py` (`demo_responder`)
- Test: `backend/tests/test_reading_glossary.py`

**Interfaces:**
- Consumes: Tasks 1 e 2; `LLMClient.structured`, `estimate_input_tokens` (`tutor/spend.py`), `estimate_cost` (`llm/pricing.py`), `repo.record_usage(db, session_id=None, owner_kind="owner", usage, cost)`.
- Produces:
  - `class GlossEntry(BaseModel)`: `form`, `lemma`, `pos`, `meaning_pt`; `class PageGlossary(BaseModel)`: `entries: list[GlossEntry]`.
  - `GLOSS_MAX_TOKENS = 8192`; `MEANING_MAX_CHARS = 60`.
  - `gloss_system() -> SystemPrompt`: instruções fixas (significado no contexto deste texto, em português, curto; `pos` em português; `lemma` na forma base em inglês; uma entrada por forma pedida, sem inventar formas).
  - `gloss_messages(page_text: str, forms: list[str]) -> list[ChatMessage]`: uma mensagem `user` no formato fixo abaixo (o `demo_responder` depende dele):

    ```
    Words: <forma1>, <forma2>
    Text:
    <texto da página>
    ```

  - `async def gloss_page(db, llm: LLMClient, settings: Settings, page: ReadingPage) -> int`: chama o LLM com `settings.gloss_model`; JSON inválido → mais uma chamada; falhou de novo → `LLMError`. Normaliza `form`; descarta entradas fora de `glossable_forms(page.text)` e repetidas; corta `meaning_pt` em 60 caracteres; liga `word_id` quando `form` ou `lemma` normalizados existem em `words.word`; grava as entradas e o uso (`llm_usage`, dono, `session_id` nulo). Devolve o número de entradas gravadas.
  - `estimate_gloss_cost(pages: list[ReadingPage], settings: Settings) -> Decimal`: pior caso por página (entrada estimada + `GLOSS_MAX_TOKENS` de saída).
- Produces (CLI): `parlo gloss-readings [--yes]`: lista as páginas sem glossário, imprime `N páginas, custo estimado até US$ X` e pede `Continuar? [s/N]` (sem `--yes`; qualquer resposta diferente de `s` ou EOF aborta com código 1); processa página a página e no fim imprime as páginas que falharam (código 1 se houver). O modelo precisa estar em `PARLO_MODEL_PRICES`, senão erro claro antes de começar.
- Produces (`demo_responder`): para `PageGlossary`, lê `Words:` e devolve uma entrada por forma: `lemma = form`, `pos = "palavra"`, `meaning_pt = f"{form} (demonstração)"`.

- [ ] **Step 1: Write failing tests** (LLM Fake roteirizado): `test_gloss_page_saves_entries_and_usage`; `test_extra_and_duplicate_forms_dropped`; `test_missing_forms_left_without_gloss`; `test_long_meaning_truncated_to_60`; `test_form_normalized_before_matching` (`"Don’t"` casa com `don't`); `test_word_id_linked_by_form_or_lemma`; `test_invalid_output_retried_once`; `test_invalid_output_twice_raises`; `test_function_words_not_requested` (inspeciona a mensagem enviada); `test_estimate_gloss_cost_positive`; `test_cli_aborts_without_confirmation`; `test_cli_with_yes_glosses_pending_pages_only`; `test_cli_unknown_model_price_errors`; `test_demo_responder_returns_page_glossary`.
- [ ] **Step 2:** `uv run pytest tests/test_reading_glossary.py -v`. Expected: FAIL.
- [ ] **Step 3:** Carregar a skill `claude-api`; implementar.
- [ ] **Step 4:** Rodar a suíte inteira, `ruff check .`, `mypy src`. Expected: PASS e sem erros.
- [ ] **Step 5: Commit** `feat(reading): glossário das páginas pelo LLM`.

---

### Task 4: Rotas públicas de leitura

**Files:**
- Create: `backend/src/parlo/api/readings.py`
- Modify: `backend/src/parlo/api/schemas.py`, `backend/src/parlo/app.py`
- Test: `backend/tests/test_api_readings.py`

**Interfaces:**
- Consumes: `repository.py` da Task 2.
- Produces (schemas):
  - `BookOut`: `id`, `title`, `author`, `level`, `gutenberg_id`, `pages: int`.
  - `GlossWordOut`: `ipa`, `level`, `definition`.
  - `GlossOut`: `lemma`, `pos`, `meaning_pt`, `word: GlossWordOut | None`.
  - `PageOut`: `book: BookOut`, `page: int`, `total_pages: int`, `section_title: str`, `paragraphs: list[str]`, `glossary: dict[str, GlossOut]` (chave = forma normalizada), `source_url: str` (`https://www.gutenberg.org/ebooks/{gutenberg_id}`).
- Produces (rotas, sem autenticação nem cookie):
  - `GET /api/readings` → `list[BookOut]`.
  - `GET /api/readings/{book_id}/pages/{n}` → `PageOut`; `n < 1`, `n > total` ou livro inexistente → 404 `{"detail": {"code": "page_not_found"}}`.
  - As duas respostas com `Cache-Control: public, max-age=3600`.

- [ ] **Step 1: Write failing tests:** `test_list_books_with_page_counts_without_login`; `test_page_returns_paragraphs_glossary_and_credit`; `test_glossary_includes_dataset_word_when_linked`; `test_page_zero_and_past_end_and_unknown_book_404`; `test_page_without_glossary_returns_empty_map`; `test_cache_control_header`.
- [ ] **Step 2:** `uv run pytest tests/test_api_readings.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implementar e registrar o router.
- [ ] **Step 4:** Rodar a suíte inteira. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): rotas públicas de leitura`.

---

### Task 5: Evals do glossário

**Files:**
- Create: `backend/evals/gloss_cases.yaml`
- Modify: `backend/evals/run.py`, `docs/evals.md`
- Test: `backend/tests/test_evals_runner.py`

**Interfaces:**
- Produces: caso = `id`, `text` (trecho curto em inglês), `form`, `accepted` (lista de trechos em português, qualquer um aceito, sem diferenciar maiúsculas). CLI `--suite gloss`; chama `gloss_system()` e `gloss_messages(text, [form])` com `llm.structured(..., schema=PageGlossary)`, sem banco. Métrica: fração de casos em que `meaning_pt` contém algum trecho de `accepted`.
- Pelo menos 10 casos com palavras ambíguas: `bank` (rio: "margem"; dinheiro: "banco"), `bark` (cachorro e árvore), `light` (luz e leve), `match` (fósforo e partida), `fair` (justo e feira).

- [ ] **Step 1: Write failing tests:** `test_gloss_cases_file_is_valid` (campos presentes; `form` aparece em `text` depois de normalizar); `test_score_gloss_case` (entrada montada à mão: acerto, erro e forma ausente).
- [ ] **Step 2:** Rodar. Expected: FAIL.
- [ ] **Step 3:** Implementar e documentar em `docs/evals.md`.
- [ ] **Step 4:** Rodar. Expected: PASS.
- [ ] **Step 5: Commit** `test(evals): casos de avaliação do glossário`.

---

### Task 6: Frontend, normalização, lista de livros e navegação

**Files:**
- Create: `frontend/src/reading/normalize.ts`, `frontend/src/reading/normalize.test.ts`, `frontend/src/pages/Readings.tsx`, `frontend/src/pages/Readings.test.tsx`
- Modify: `frontend/src/api/types.ts`, `frontend/src/App.tsx`, `frontend/src/pages/Terms.tsx`
- Test: os arquivos acima

**Interfaces:**
- Produces (`normalize.ts`): `WORD_PATTERN = /\p{L}+(?:['’-]\p{L}+)*/gu`; `normalize(word: string): string`; `tokenize(text: string): Array<{ text: string; word: string | null }>` (pedaços em ordem; `word` é a forma normalizada ou `null` para o que não é palavra; juntar os `text` devolve o original).
- Produces (`types.ts`): `Book`, `GlossWord`, `Gloss`, `ReadingPage`, espelhando os schemas da Task 4.
- Produces (`lastPage`): `readLastPage(bookId): number | null` e `saveLastPage(bookId, page)` em `frontend/src/reading/lastPage.ts`, chave `parlo:reading:<bookId>`, com try/catch (sem `localStorage` → `null` e nada gravado).
- Rotas: `/leitura` → `Readings`; `/leitura/:bookId/:page` → `Reader` (Task 7; criar um placeholder mínimo agora).
- `Readings`: livros agrupados por nível (Iniciante, Intermediário, Avançado), com autor e "N páginas"; link "Começar" para a página 1 e "Continuar na página N" quando houver página salva.
- Cabeçalho (`App.tsx`): link público "Leitura" (ícone `BookOpen`), visível para todos, fora do `TopNav`.
- Termos: seção "Textos de leitura": os livros são do Project Gutenberg, em domínio público nos Estados Unidos; o glossário é gerado por IA e pode conter erros.

- [ ] **Step 1: Write failing tests:** `normalize.test.ts` roda os casos de `backend/tests/data/word-normalization-cases.json` (lido com `fs` pelo caminho relativo) contra `tokenize` e confere que juntar os pedaços devolve o texto; `Readings` agrupa por nível, mostra páginas, mostra "Continuar na página 3" com página salva e funciona quando `localStorage` lança erro; o cabeçalho mostra "Leitura" para visitante sem login; Termos mencionam o Project Gutenberg.
- [ ] **Step 2:** `npx vitest run src/reading src/pages/Readings.test.tsx`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** `npm run check`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): lista de livros e navegação da leitura`.

---

### Task 7: Frontend, página de leitura com glossário

**Files:**
- Create: `frontend/src/components/GlossWord.tsx`, `frontend/src/components/GlossWord.test.tsx`, `frontend/src/pages/Reader.test.tsx`
- Modify: `frontend/src/pages/Reader.tsx` (substitui o placeholder), `frontend/src/styles/app.css`
- Test: os arquivos acima

**Interfaces:**
- Consumes: `tokenize`, `saveLastPage`, tipos da Task 6.
- `GlossWord({ text, gloss, open, onToggle })`: palavra com sublinhado pontilhado quando `gloss.word` existe; tooltip com a forma, `lemma`, `pos`, `meaning_pt` e, se houver, IPA, nível e definição em inglês. Abre no hover (mouse) e no toque (`onClick` alterna); `Escape` fecha. Só um tooltip aberto por vez (estado no `Reader`). Fade curto, desligado em `prefers-reduced-motion`.
- `Reader`: carrega `GET /api/readings/:bookId/pages/:page`; título do livro, título da seção, "Página 3 de 12"; parágrafos com `tokenize`, e cada palavra com entrada no glossário vira `GlossWord`; navegação Anterior e Próxima (desabilitadas nas pontas); seção "Vocabulário desta página" (lista em ordem alfabética: palavra, classe, significado), acessível por teclado e leitor de tela; crédito no fim (autor, título, "Fonte: Project Gutenberg" com link para `source_url`). Salva a página com `saveLastPage`. Erro 404 → "Página não encontrada" com link para `/leitura`.
- Tipografia para leitura longa: largura de linha de cerca de 65 caracteres, entrelinha 1,7, fonte do corpo existente.

- [ ] **Step 1: Write failing tests:** `GlossWord` abre no hover e mostra significado, abre e fecha no clique, fecha com `Escape`, mostra IPA e definição só quando `gloss.word` existe; `Reader` renderiza parágrafos, transforma em `GlossWord` só as palavras com glossário (inclusive "Don’t" casando com `don't`), abre um tooltip e fecha o anterior ao abrir outro, desabilita Anterior na página 1 e Próxima na última, lista o vocabulário em ordem alfabética, mostra o crédito com o link certo, salva a última página e trata 404.
- [ ] **Step 2:** `npx vitest run src/components/GlossWord.test.tsx src/pages/Reader.test.tsx`. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** `npm run check` e `npm run build`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): página de leitura com glossário`.

---

### Task 8: E2E, ambiente e documentação

**Files:**
- Create: `frontend/e2e/reading.spec.ts`, `backend/tests/data/readings/pg90002.txt` (se a Task 2 ainda não criou)
- Modify: `docker-compose.yml` (comando do serviço `api`), `.github/workflows/ci.yml` (job `e2e`), `README.md`
- Test: o próprio e2e

**Interfaces:**
- O backend do e2e importa os livros de teste e gera o glossário com o provider fake: depois do `import-words`, `parlo import-readings --catalog tests/data/readings/readings.yaml --source-dir tests/data/readings` e `parlo gloss-readings --yes`. Mesmos comandos no job `e2e` do CI.

- [ ] **Step 1: Write the e2e:** visitante sem login clica em "Leitura", abre um livro, passa o mouse numa palavra e vê o significado de demonstração, vai para a próxima página, volta para `/leitura` e vê "Continuar na página 2", e confere o crédito do Project Gutenberg.
- [ ] **Step 2:** Rodar o e2e no container do Playwright (comando nas Global Constraints). Expected: FAIL antes do ajuste do compose, PASS depois, com os três specs (conversa, escrita e leitura) verdes.
- [ ] **Step 3:** Atualizar o README: seção do módulo de leitura, como importar os livros (`parlo import-readings`), como gerar o glossário (`parlo gloss-readings`, que gasta créditos da Anthropic), crédito ao Project Gutenberg e link para a spec. Sem travessões.
- [ ] **Step 4:** Rodar backend (`pytest`, `ruff check .`, `mypy src`), frontend (`npm run check`, `npm run build`) e e2e. Expected: tudo verde.
- [ ] **Step 5: Commit** `test(e2e): fluxo de leitura` e `docs: módulo de leitura no README`.
