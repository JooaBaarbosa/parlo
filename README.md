# Parlo

Parlo é um tutor de conversação em inglês feito para brasileiros que querem praticar no trabalho, em entrevistas e no dia a dia. Você escolhe um cenário e um nível, conversa com um tutor de IA que fala em inglês e recebe correções de gramática, vocabulário e naturalidade, com explicações em português. Cada sessão traz seis palavras-alvo de um vocabulário real para você usar na conversa, e ao final há um relatório com o placar das palavras e pontos de melhoria. Existe uma demo pública limitada (uma sessão de conversa e uma de escrita por visitante, dados apagados em 24 horas) e um modo para o dono da instância, sem esse limite.

## Módulos

- Módulo 1, conversação: você conversa com o tutor, recebe correções a cada mensagem e um relatório ao final.
- Módulo 2, produção escrita: na nova sessão, escolha o modo Escrita. Você escreve uma frase para cada palavra-alvo e, no fim, um texto curto que usa as palavras. Cada texto é corrigido pelo tutor, com versão melhorada e comentário em português, e você pode reescrever uma vez ou pular uma frase. O relatório mostra o placar das palavras, a seção Tarefa com as tentativas e as correções da sessão.

## Stack

- Backend: Python 3.15, FastAPI, SQLAlchemy 2 assíncrono, Alembic, PostgreSQL 18, SDK da Anthropic, gerenciado com uv.
- Frontend: React 19, TypeScript, Vite, React Router.
- Testes: pytest (backend), Vitest (frontend), Playwright (e2e).
- CI: GitHub Actions.

## Arquitetura

O frontend é uma SPA que fala com a API do backend por HTTP e recebe as respostas do tutor em streaming (SSE). A cada mensagem, o backend monta o contexto da sessão (cenário, nível e palavras-alvo sorteadas do vocabulário no Postgres), transmite a resposta do tutor e, em paralelo, pede ao LLM uma análise estruturada da mensagem do usuário (correções e uso das palavras-alvo). Ao encerrar, o relatório é gerado e salvo, e o progresso por palavra alimenta os próximos sorteios. O provider do LLM é uma interface com duas implementações, Anthropic e uma fake determinística usada em testes e no e2e. Os custos são registrados por chamada e a demo respeita um orçamento diário. A autenticação do dono usa senha com hash argon2 e cookie assinado; visitantes da demo recebem um cookie próprio, com limite por IP.

## Como rodar localmente

Requisitos: Docker Desktop (os comandos do backend rodam em contêineres, porque o Python nativo não carrega algumas extensões no Windows) e Node 24.

```bash
docker compose up -d db
cp backend/.env.example backend/.env       # ajuste os valores
docker compose run --rm backend uv run alembic upgrade head
docker compose run --rm backend uv run parlo import-words --download
docker compose run --rm backend uv run parlo hash-password   # cole o hash em PARLO_OWNER_PASSWORD_HASH
docker compose run --rm --service-ports backend uv run uvicorn parlo.app:create_app --factory --host 0.0.0.0 --port 8000
cd frontend && npm ci && npm run dev
```

Para usar o LLM real, defina `PARLO_LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` e os preços atuais em `PARLO_MODEL_PRICES`. Com `fake` o app funciona sem custo.

O script que cria o banco `parlo_test` só roda na primeira inicialização do volume do Postgres. Se o banco de testes não existir, recrie o volume com `docker compose down -v` (apaga os dados locais).

Em produção, o proxy reverso precisa sobrescrever o cabeçalho `X-Forwarded-For` (nunca repassar o valor do cliente), pois o limite de uso da demo por IP depende dele. Só então use `PARLO_TRUST_PROXY=true`.

## Testes

- Backend (Postgres do compose): `docker compose run --rm backend uv run pytest -v`, mais `uv run ruff check .` e `uv run mypy src`.
- Frontend: `cd frontend && npm run check` (tipos, lint e testes) e `npm run build`.
- E2E (Playwright, provider fake, com os fluxos de conversa e de escrita): suba o backend de teste com `docker compose --profile e2e up -d api` e rode `cd frontend && npx playwright install chromium && npx playwright test`. O Playwright constrói e serve o frontend com `vite preview` (porta 4173). Sem Docker, defina `PARLO_DATABASE_URL`, aplique as migrações, importe `backend/tests/data/e2e_words.csv` e deixe o Playwright iniciar o uvicorn (é o que o CI faz).

## Evals

Os evals usam a API real e custam dinheiro. Precisam de `ANTHROPIC_API_KEY`. Há dois conjuntos: a análise dos turnos da conversa e a correção da escrita (`--suite writing`). Veja como rodar cada um em [docs/evals.md](docs/evals.md).

## Dataset e licença

O vocabulário vem do dataset [Oxford English Vocabulary (with IPA and Collocations)](https://www.kaggle.com/datasets/mohammadkhr/oxford-english-vocabulary-with-ipa-and-collocations), de Mohammad Kazem Harandi, licenciado sob [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). O CSV completo não é versionado; `parlo import-words --download` baixa o arquivo. Os arquivos de teste em `backend/tests/data` contêm algumas linhas do dataset, com o mesmo crédito e licença. Detalhes em [docs/dataset.md](docs/dataset.md).

## Documentação

- Especificação: [docs/superpowers/specs/2026-11-09-parlo-tutor-conversacao-design.md](docs/superpowers/specs/2026-11-09-parlo-tutor-conversacao-design.md)
- Plano de implementação: [docs/superpowers/plans/2026-11-09-parlo-tutor-conversacao.md](docs/superpowers/plans/2026-11-09-parlo-tutor-conversacao.md)
- Módulo 2 (escrita): [docs/superpowers/specs/2026-11-10-parlo-producao-escrita-design.md](docs/superpowers/specs/2026-11-10-parlo-producao-escrita-design.md)
