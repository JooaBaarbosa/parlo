# Checklist antes do deploy (Task 18)

Itens levantados nas revisões do módulo 1 que precisam ser resolvidos junto com o deploy.

## Bloqueiam o deploy
- Escolher o provedor (Fly.io, Render ou Railway) comparando preços atuais.
- Definir como ler o IP do cliente: o proxy do provedor sobrescreve ou acrescenta `X-Forwarded-For`? Ajustar `client_ip` (entrada mais à direita ou cabeçalho do provedor). O limite da demo e o do login por IP dependem disso.
- Configurar `PARLO_MODEL_PRICES` com os preços atuais da Anthropic (input, output, cache_read, cache_write) para os dois modelos. A aplicação não sobe sem isso.
- Gerar `PARLO_SECRET_KEY` forte; `PARLO_COOKIE_SECURE=true`; `PARLO_TRUST_PROXY=true` só se o proxy for confiável.
- Domínio próprio para frontend e API (subdomínios do mesmo domínio, por causa do cookie `SameSite=Lax`).
- Comando de release no provedor: `alembic upgrade head` (a imagem não roda migrações sozinha).

## Recomendados
- Tamanho do pool do banco: cada streaming ativo usa uma conexão para a trava de turno, mais as da própria requisição. Ajustar ao limite de conexões do Postgres escolhido (padrão do SQLAlchemy: 5 + 10 de overflow).
- Rodar os evals com a chave real e preencher `docs/evals.md`.

## Resolvidos
- `backend/Dockerfile` de produção (multi-stage, usuário sem root, `PARLO_SCENARIOS_PATH=/app/scenarios.yaml`). Testado local: migração, `/api/health`, início da demo.
- Limite de login: 10 falhas por IP em 15 minutos devolvem 429 `login_rate_limited`, mesmo com a senha certa.
- Migração 0003: tabela `login_failures` e índices em `llm_usage(owner_kind, created_at)`, `llm_usage(session_id)`, `sessions(visitor_id)`, `visitors(ip, created_at)` e `login_failures(ip, created_at)`.
- Cliente `AsyncAnthropic` fechado no shutdown.
- `try_turn_lock` invalida a conexão quando o commit é cancelado depois de obter a trava (antes ela voltava ao pool ainda presa).
- Teste de regressão para a liberação da trava após desconexão do cliente.
- Ícones de app: `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`, versão maskable e `manifest.webmanifest`.
