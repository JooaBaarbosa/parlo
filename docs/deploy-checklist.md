# Checklist antes do deploy (Task 18)

Itens levantados nas revisões do módulo 1 que precisam ser resolvidos junto com o deploy.

## Bloqueiam o deploy
- Escolher o provedor (Fly.io, Render ou Railway) comparando preços atuais.
- Definir como ler o IP do cliente: o proxy do provedor sobrescreve ou acrescenta `X-Forwarded-For`? Ajustar `client_ip` (entrada mais à direita ou cabeçalho do provedor). O limite da demo por IP depende disso.
- Dockerfile de produção: colocar `scenarios.yaml` onde `Settings.scenarios_path` espera, ou definir `PARLO_SCENARIOS_PATH`.
- Configurar `PARLO_MODEL_PRICES` com os preços atuais da Anthropic (input, output, cache_read, cache_write) para os dois modelos. A aplicação não sobe sem isso.
- Gerar `PARLO_SECRET_KEY` forte; `PARLO_COOKIE_SECURE=true`; `PARLO_TRUST_PROXY=true` só se o proxy for confiável.
- Domínio próprio para frontend e API (subdomínios do mesmo domínio, por causa do cookie `SameSite=Lax`).

## Recomendados
- Limitar tentativas de login por IP.
- Índices em `llm_usage(owner_kind, created_at)`, `llm_usage(session_id)` e `sessions(visitor_id)`.
- Fechar o cliente `AsyncAnthropic` no shutdown.
- Tamanho do pool do banco: cada streaming ativo usa uma conexão para a trava de turno, mais as da própria requisição.
- `try_turn_lock`: invalidar a conexão se o commit for cancelado depois de obter a trava.
- Teste de regressão para a liberação da trava após desconexão do cliente.
- Ícones de app (apple-touch-icon e manifest) além do favicon.
- Rodar os evals com a chave real e preencher `docs/evals.md`.
