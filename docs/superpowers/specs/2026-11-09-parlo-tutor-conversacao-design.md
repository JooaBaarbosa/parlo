# Parlo: Módulo 1, Tutor de conversação (design)

Data: 2026-11-09
Status: aprovado em conversa, aguardando revisão da spec escrita

## 1. Objetivo

Parlo é um web app para estudar inglês usando o dataset
[Oxford English Vocabulary with IPA and Collocations](https://www.kaggle.com/datasets/mohammadkhr/oxford-english-vocabulary-with-ipa-and-collocations)
(3.430 palavras, níveis beginner/intermediate/advanced, IPA, definição, exemplos,
notas de uso, collocations, 334 categorias).

Finalidade dupla:

- **Uso real:** ferramenta diária do dono para praticar inglês.
- **Portfólio:** vitrine de AI Engineering (LLM, saída estruturada, evals, controle de custo).

### Roadmap de módulos

Cada módulo tem seu próprio ciclo spec → plano → implementação.

1. **Tutor de conversação** (esta spec). Cria também a base comum: dataset no banco, módulo `llm`, registro de progresso por palavra.
2. Prática de produção escrita (frases com palavras-alvo, correção pelo LLM).
3. Repetição espaçada (alimentada por `word_progress`).
4. Pronúncia (TTS, avaliação de fala).

### Critérios de sucesso do módulo 1

- O dono consegue escolher um cenário e um nível, conversar por texto com o tutor e receber correções e um relatório final.
- O tutor encaixa as palavras-alvo na conversa e o sistema registra, por palavra, se foi usada corretamente, usada errado ou não usada.
- Visitantes conseguem testar uma demo limitada sem cadastro, com teto de gasto garantido.
- A arquitetura permite adicionar voz (STT/TTS) sem alterar o motor do tutor.

## 2. Decisões tomadas

| Tema | Decisão |
|---|---|
| Modalidade | Texto agora; arquitetura preparada para voz |
| Plataforma | Web app |
| Usuários | Só o dono (login) + demo pública limitada |
| LLM | Claude (Anthropic), atrás de um módulo `llm` fino e próprio, sem framework de abstração |
| Formato de sessão | Cenário com palavras-alvo; entrevistas são um tipo de cenário de primeira classe |
| Correção | `practice`: em linha + relatório; `interview`: só relatório |
| Stack | Backend FastAPI (Python 3.15, uv) + Postgres; frontend Vite + React + TypeScript |
| Nível | Escolhido pelo usuário no início da sessão |

## 3. Arquitetura

Monorepo:

```
parlo/
  backend/    FastAPI, uv, Python 3.15
  frontend/   Vite + React + TypeScript
  docs/
```

### 3.1 Módulos do backend

| Módulo | Responsabilidade | Depende de |
|---|---|---|
| `vocab` | Importa o CSV para `words` (idempotente); consulta por nível/categoria; sorteia palavras-alvo | banco |
| `scenarios` | Carrega a lista curada de cenários de um arquivo versionado | nada |
| `llm` | Contrato com `stream_text(...)` (resposta em streaming) e `structured(...)` (JSON validado por schema Pydantic). Implementações: Anthropic e Fake | SDK Anthropic |
| `tutor` | Motor da sessão: monta o prompt, executa o turno, dispara a análise | `llm`, `vocab`, `scenarios`, `sessions` |
| `sessions` | Persistência de sessões, mensagens, análises, progresso | banco |
| `reports` | Gera o relatório final | `sessions`, `llm` |
| `auth` | Login do dono; visitante anônimo da demo; limites | banco |

O `tutor` recebe e devolve texto. A voz entrará como camada externa
(áudio → STT → texto; texto → TTS → áudio) sem mudar o `tutor`.

### 3.2 Cenários

Arquivo versionado `backend/scenarios.yaml` com, por cenário:

- `id`, `title`, `description`
- `type`: `practice` | `interview`
- `categories`: categorias do dataset de onde vêm as palavras-alvo
- `levels`: níveis compatíveis
- `tutor_role`: instruções do papel do tutor (ex.: entrevistador de vaga backend)

Lista inicial (mínimo): entrevista técnica, entrevista comportamental, reunião de trabalho,
viagem, small talk, consulta médica.

### 3.3 Fluxo de um turno

1. O usuário envia uma mensagem; ela é persistida.
2. Em paralelo:
   - **(a) Resposta:** `llm.stream_text` gera a resposta do tutor, enviada ao frontend via SSE e persistida ao final.
   - **(b) Análise:** `llm.structured` analisa a mensagem do usuário e devolve correções e status de cada palavra-alvo.
3. Em `practice`, a análise é enviada ao frontend como evento SSE e exibida abaixo da mensagem do usuário. Em `interview`, é persistida e fica oculta até o relatório.

Resposta e análise são chamadas separadas: o tutor conversa de forma natural e a análise
produz dados estruturados e confiáveis.

### 3.4 Frontend

Telas: início (hero + demo), login, escolha de cenário e nível, chat, relatório, histórico de sessões,
Privacidade, Termos.

## 4. Dados

### 4.1 Tabelas (Postgres)

- **`words`**: `id`, `word` (único), `ipa`, `level`, `categories[]`, `definition`, `examples[]`, `usage_notes`, `collocations[]`.
- **`sessions`**: `id`, `owner_kind` (`owner` | `visitor`), `visitor_id` (nulo para o dono), `scenario_id`, `level`, `status` (`active` | `finished`), `created_at`, `finished_at`.
- **`session_words`**: `session_id`, `word_id`.
- **`messages`**: `id`, `session_id`, `role` (`user` | `tutor`), `content`, `position`, `created_at`.
- **`analyses`**: `message_id`, `status` (`ok` | `unavailable`), `corrections` (lista de `{original, suggestion, kind: grammar|vocab|naturalness, explanation}`), `word_usage` (lista de `{word_id, status: used_correctly|used_incorrectly|not_used}`).
- **`word_progress`**: `word_id`, `correct_count`, `incorrect_count`, `unused_count`, `last_seen_at`. Só do dono; visitantes não geram progresso.
- **`llm_usage`**: `id`, `session_id`, `owner_kind`, `model`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `estimated_cost`, `created_at`.

### 4.2 Importação do dataset

- Comando CLI do backend lê o CSV e faz upsert por `word`.
- Campos `categories`, `examples` e `collocations` vêm como listas JSON dentro do CSV.
- A licença do dataset deve ser verificada no Kaggle antes de versionar o CSV no repositório; se não permitir redistribuição, o CSV fica fora do git e o README explica como baixá-lo.
- Crédito ao autor do dataset no README e no rodapé do app.

### 4.3 Seleção de palavras-alvo

- Filtra `words` por `level` da sessão e interseção com `categories` do cenário.
- Sorteia 6 palavras. Palavras com `correct_count >= 3` têm peso reduzido no sorteio.
- Se o filtro devolver menos de 6 palavras, completa com palavras do mesmo nível de qualquer categoria.

### 4.4 Relatório final

Gerado quando o usuário encerra a sessão ou ao atingir o limite de turnos (dono: 30 turnos por sessão; demo: 8).

- **Placar das palavras-alvo:** calculado a partir de `analyses` (determinístico, sem LLM). Status final de cada palavra: `used_correctly` se usada corretamente ao menos uma vez; senão `used_incorrectly` se usada errado ao menos uma vez; senão `not_used`. Palavras não usadas ou usadas errado aparecem com definição, IPA e um exemplo.
- **Erros recorrentes:** correções agrupadas por `kind`.
- **Feedback gerado pelo LLM:** 2 a 3 pontos de melhoria; em `interview`, avaliação curta de clareza, estrutura e vocabulário profissional.
- Turnos com análise `unavailable` são sinalizados no relatório.
- Ao finalizar uma sessão do dono, `word_progress` é atualizado com o placar.

## 5. Acesso, demo e custo

### 5.1 Dono

- Usuário único com credenciais em variáveis de ambiente (senha armazenada como hash).
- Sessão por cookie httpOnly, `Secure`, `SameSite=Lax`.
- Sem tela de cadastro.

### 5.2 Demo pública

- Botão "Experimentar a demo" na página inicial; cria visitante anônimo identificado por cookie.
- Limites: 1 sessão por visitante, até 8 turnos.
- Rate limit por IP.
- Dados de visitantes apagados após 24h (job periódico).
- Teto global de gasto diário da demo (configurável). Ao atingir, a demo exibe mensagem clara de limite diário; o uso do dono não é afetado.
- A interface identifica a demo como demo.

### 5.3 Modelos e custo

- Modelo do dono e modelo da demo configuráveis por variável de ambiente (dono: modelo mais capaz; demo: modelo mais barato). IDs e preços confirmados na implementação.
- Uso de tokens registrado em `llm_usage` a cada chamada; o teto da demo é calculado a partir dessa tabela.
- Prompt caching na parte fixa do prompt (instruções do cenário + palavras-alvo).
- Histórico enviado ao LLM limitado em tamanho; sem sumarização no módulo 1.

## 6. Tratamento de erros

| Falha | Comportamento |
|---|---|
| LLM falha ou estoura timeout na resposta | Mensagem do usuário permanece salva; UI mostra erro e botão de reenviar; histórico preservado |
| Stream interrompido | Resposta parcial descartada (não persistida); usuário pode reenviar |
| Análise falha | Conversa não é bloqueada; `analyses.status = unavailable`; uma nova tentativa em background |
| Análise com JSON inválido | Validação Pydantic; 1 nova tentativa; se falhar, trata como análise indisponível |
| Teto da demo atingido | Novas sessões e turnos da demo recusados com mensagem clara |
| Limite de turnos atingido | Sessão encerrada e relatório gerado |

## 7. Testes e qualidade

- **Backend (pytest):** unitários de `vocab` (importação, filtro, sorteio com pesos, complemento), `scenarios`, placar do relatório. Testes do `tutor` e das rotas com `llm` Fake: fluxo do turno, `practice` vs `interview`, falhas de resposta/análise/stream, limites e teto da demo. Postgres real em container nos testes.
- **Evals de IA:** conjunto versionado de mensagens com erros conhecidos e uso certo/errado de palavras-alvo, executado contra o modelo real sob demanda (fora do CI padrão). Mede acerto da análise; usado para comparar prompts e modelos.
- **Frontend:** Vitest nos componentes de correção e placar; Playwright e2e do fluxo completo (cenário → conversa → encerrar → relatório) contra backend com LLM Fake.
- **CI (GitHub Actions):** ruff, mypy (modo strict), ESLint, `tsc`, testes backend, testes frontend, e2e.

## 8. Deploy

- Backend e Postgres em provedor de containers (escolha entre Fly.io, Render e Railway feita no plano, comparando custo vigente).
- Frontend como site estático.
- Domínio próprio.
- Todas as versões (Python, libs, Node, imagens Docker, actions) verificadas e fixadas como estáveis atuais no momento da implementação.

## 9. Regras de UI

Seguem o `CLAUDE.md` da pasta:

- Sem gradiente roxo, sem botões pílula, ícones SVG (Lucide), sem emojis como ícones.
- Movimento discreto, respeitando `prefers-reduced-motion`; sem cursor customizado.
- Hero claro sobre o que é e para quem: pratique conversação em inglês com um tutor de IA que treina vocabulário real.
- Sem métricas, depoimentos ou contadores inventados; sem selo "feito com IA".
- Sem travessões nos textos da interface e da documentação pública.
- Favicon próprio.
- Páginas de Privacidade e Termos linkadas no rodapé. A de Privacidade informa que as mensagens são enviadas à API da Anthropic e que dados da demo são apagados em 24h.

## 10. Fora do escopo do módulo 1

- Voz (STT/TTS) e avaliação de pronúncia.
- Algoritmo de repetição espaçada (apenas `word_progress` é registrado).
- Módulo de produção escrita.
- Teste de nivelamento.
- Multiusuário com cadastro.
- Sumarização de histórico longo.
