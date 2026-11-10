# Parlo: Módulo 2, Produção escrita (design)

Data: 2026-11-10
Status: decisões tomadas em conversa, aguardando revisão da spec escrita

## 1. Objetivo

Treinar a escrita em inglês com as mesmas palavras-alvo e cenários do módulo 1. Cada sessão
tem duas partes:

1. **Aquecimento:** uma frase por palavra-alvo.
2. **Tarefa curta:** um texto ligado ao cenário (e-mail, mensagem, resposta de entrevista),
   em que o usuário tenta reaproveitar as palavras-alvo.

Cada item é corrigido pelo LLM. Depois da correção, o usuário pode reescrever o item uma vez
e receber uma segunda avaliação curta.

### Critérios de sucesso

- O dono escolhe cenário, nível e modo "Escrita", escreve as frases e a tarefa e recebe correção
  com explicação em cada item.
- A reescrita opcional mostra se o problema foi resolvido.
- O relatório final mostra o placar das palavras e os erros agrupados por tipo, sem chamada extra
  ao LLM.
- `word_progress` passa a receber dados também da escrita (só do dono).
- A demo pública inclui a escrita, sob o mesmo teto de gasto diário.

## 2. Decisões tomadas

| Tema | Decisão |
|---|---|
| Formato | Aquecimento com frases soltas + tarefa curta no final da mesma sessão |
| Depois da correção | Reescrita opcional, uma vez por item, com segunda avaliação curta |
| Origem da tarefa | Cada cenário de `scenarios.yaml` ganha um campo `writing_task` |
| Palavras-alvo | As mesmas 6 do sorteio atual (`pick_target_words`, sem mudança) |
| Ordem dos itens | 6 frases (uma por palavra) e depois a tarefa; o usuário pode pular itens |
| Persistência | Reaproveita `sessions` com uma coluna `kind`; itens e tentativas em tabelas novas |
| Entrega da correção | Resposta JSON comum (sem SSE), uma chamada `llm.structured` por tentativa |
| Progresso por palavra | Conta a primeira tentativa de cada item; a reescrita não infla o progresso |
| Relatório | Determinístico (placar + erros agrupados + comentário da tarefa), sem LLM extra |
| Demo | Visitante pode ter 1 sessão de conversa e 1 de escrita; mesmo teto diário |
| Evals | Casos novos de escrita no conjunto de evals existente |

## 3. Fluxo

1. Em "Nova sessão", o usuário escolhe o modo (Conversa ou Escrita), o cenário e o nível.
2. O backend sorteia as 6 palavras e cria 7 itens: posições 0 a 5 são frases (uma palavra cada),
   posição 6 é a tarefa do cenário.
3. Para cada item, o usuário escreve e envia. O backend grava a tentativa como `pending`, chama
   o LLM e grava o resultado (`ok` ou `failed`).
4. Com a tentativa 1 corrigida, o usuário pode reescrever (tentativa 2) ou seguir. Não existe
   tentativa 3.
5. O usuário pode pular um item ou encerrar a sessão a qualquer momento. Itens sem tentativa
   contam como `not_used` no placar.
6. Ao encerrar, a sessão vira `finished`, o relatório é montado e, para o dono, `word_progress`
   é atualizado.

## 4. Cenários

Cada cenário recebe o campo obrigatório `writing_task`:

```yaml
writing_task:
  genre: email            # email | message | answer | paragraph
  instruction: >-
    Escreva o e-mail de follow-up da reunião: resuma o que foi decidido,
    os próximos passos e os prazos.
  words: {beginner: [40, 80], intermediate: [80, 150], advanced: [120, 200]}
```

- `instruction` em português, mostrada ao usuário e enviada ao LLM como contexto.
- `words` é a faixa de palavras sugerida por nível. Não é bloqueante: o LLM comenta se o texto
  ficou muito curto ou longo.
- Os 6 cenários atuais recebem uma tarefa cada (entrevista técnica e comportamental: resposta
  escrita a uma pergunta; reunião: e-mail de follow-up; viagem: mensagem ao hotel; conversa
  informal: mensagem a um amigo; consulta médica: mensagem para marcar ou explicar sintomas).

## 5. Dados

### 5.1 Mudanças e tabelas novas (migração 0004)

- **`sessions.kind`**: `conversation` | `writing`, padrão `conversation`. As sessões existentes
  continuam como conversa. Reaproveitar a tabela mantém o `llm_usage`, a limpeza de visitantes
  (cascata), o histórico e o teto da demo funcionando sem duplicar código.
- **`writing_items`**: `id`, `session_id` (FK cascata), `position`, `kind` (`sentence` | `task`),
  `word_id` (nulo na tarefa). Único em `(session_id, position)`.
- **`writing_attempts`**: `id`, `item_id` (FK cascata), `attempt` (1 ou 2), `text`,
  `status` (`pending` | `ok` | `failed`), `feedback` (JSONB, nulo enquanto não houver correção),
  `created_at`. Único em `(item_id, attempt)`.

### 5.2 Formato da correção (schema do `llm.structured`)

```
WritingFeedback
  verdict: correct | needs_work
  corrections: list[Correction]        # mesmo schema do módulo 1 (grammar | vocab | naturalness)
  word_usage: list[WordUsage]          # mesmo schema do módulo 1
  improved_version: str                # o texto reescrito de forma natural
  comment: str                         # 1 a 2 frases em português
```

- Na frase, `word_usage` avalia só a palavra do item. Na tarefa, avalia as 6 palavras.
- Na tarefa, `comment` também cobre se o texto cumpriu a instrução, o tom e o tamanho.
- Na tentativa 2, o prompt inclui a tentativa 1 e a correção anterior, e `comment` diz o que
  melhorou e o que ainda falta.
- A normalização de `word_usage` reaproveita `normalize_word_usage` do módulo 1.

## 6. Backend

### 6.1 Módulo novo `writing`

| Unidade | Responsabilidade |
|---|---|
| `writing/models.py` | `WritingItem`, `WritingAttempt` |
| `writing/repository.py` | Criar itens, gravar e atualizar tentativas, listar a sessão com itens e tentativas |
| `writing/prompts.py` | Prompt de correção (parte estável cacheável: instruções + nível + cenário; parte volátil: item e texto) |
| `writing/engine.py` | Avaliar uma tentativa: monta o prompt, chama `CallMeter.structured`, grava o resultado |
| `writing/report.py` | Placar e erros agrupados a partir das tentativas (determinístico) |

O `CallMeter` do módulo 1 (`tutor/spend.py`) é reaproveitado sem mudança para registrar custo e
reservar o gasto do visitante. A função de placar do módulo 1 é generalizada para receber
listas de `word_usage` em vez de linhas de `analyses`, e passa a servir os dois modos.

### 6.2 API

| Método e rota | Função |
|---|---|
| `POST /api/sessions` | Ganha o campo `kind` (padrão `conversation`). Com `writing`, cria também os 7 itens |
| `GET /api/sessions/{id}` | Devolve `kind`; para escrita inclui itens, tentativas e a tarefa |
| `POST /api/sessions/{id}/items/{position}/attempts` | Envia `{text}`; cria a próxima tentativa (1 ou 2) e devolve a correção |
| `POST /api/sessions/{id}/items/{position}/attempts/retry` | Reavalia a última tentativa com status `failed` |
| `POST /api/sessions/{id}/finish` | Encerra; escolhe o relatório pelo `kind` |
| `GET /api/sessions/{id}/report` | Relatório da sessão, conforme o `kind` |

Rotas de turno da conversa respondem 409 `wrong_session_kind` em sessões de escrita, e as rotas
de tentativa fazem o mesmo em sessões de conversa.

### 6.3 Limites

- Frase: até 300 caracteres. Tarefa: até 1.500 caracteres. Texto vazio ou só espaços: 422.
- No máximo 2 tentativas por item: a terceira responde 409 `no_more_attempts`.
- Envio duplo da mesma tentativa: a restrição única em `(item_id, attempt)` garante que só um
  vale; o outro recebe 409 `attempt_in_progress`.
- Sessão encerrada recusa tentativas com 409 `session_finished`.
- O limite de 40 chamadas ao LLM por sessão da demo já cobre o pior caso (7 itens × 2
  tentativas + reavaliações).

## 7. Tratamento de erros

| Falha | Comportamento |
|---|---|
| LLM falha ou estoura o tempo | Texto fica salvo com `status = failed`; a UI mostra erro e botão "Tentar de novo" (rota `retry`), que não gasta a reescrita |
| JSON inválido | Validação Pydantic; uma nova tentativa automática; se falhar de novo, `failed` |
| Teto da demo atingido | Novas sessões e tentativas da demo recusadas com a mensagem de limite diário |
| Tentativa `pending` presa (processo caiu no meio) | Uma tentativa `pending` com mais de 2 minutos é tratada como `failed` ao ler a sessão |

## 8. Frontend

- **Nova sessão:** seletor de modo (Conversa | Escrita) acima da escolha de cenário e nível.
- **Tela de escrita** (`/sessions/:id/writing`): um item por vez, com indicador "3 de 7".
  - Frase: a palavra com IPA, definição e um exemplo do dataset; campo de texto; Enviar.
  - Tarefa: a instrução do cenário, a faixa de palavras sugerida, a lista das 6 palavras e um
    contador de palavras.
  - Correção: reaproveita `CorrectionBlock`; mostra o veredito, a versão melhorada e o comentário.
  - Ações depois da correção: "Reescrever" (só na tentativa 1) e "Próximo". "Pular" fica
    disponível antes do envio.
  - Botão "Encerrar e ver relatório" sempre visível.
- **Relatório:** reaproveita a rota `/sessions/:id/report`, com a variante de escrita: placar,
  erros agrupados, a tarefa com a versão melhorada e o comentário.
- **Histórico:** mostra o modo de cada sessão (Conversa ou Escrita).
- O chat redireciona para a tela de escrita quando a sessão é de escrita, e vice-versa.
- Mesmas regras de UI do `CLAUDE.md` e do módulo 1: ícones Lucide, sem botões pílula, sem
  travessões nos textos, movimento discreto respeitando `prefers-reduced-motion`.

## 9. Testes e qualidade

- **Backend (pytest, Postgres real, LLM Fake):** criação de sessão de escrita com 7 itens;
  tentativa 1 e 2; terceira recusada; envio duplo concorrente; falha do LLM e `retry`; JSON
  inválido; sessão encerrada; rotas trocadas de modo; placar com itens pulados; `word_progress`
  só com a primeira tentativa e só do dono; limites da demo (1 sessão por modo, teto diário);
  tentativa `pending` presa; migração 0004 em banco com sessões antigas.
- **Evals:** casos de escrita com erros conhecidos e uso certo ou errado da palavra, rodados sob
  demanda contra o modelo real, no mesmo runner de `backend/evals`.
- **Frontend:** Vitest na tela de escrita (envio, correção, reescrever, pular, contador de
  palavras) e na variante do relatório; Playwright e2e do fluxo completo de escrita contra o
  backend com LLM Fake.
- **CI:** o pipeline atual já cobre tudo (ruff, mypy, ESLint, `tsc`, testes e e2e).

## 10. Fora do escopo do módulo 2

- Escrita livre sem cenário ou tarefas geradas pelo LLM.
- Mais de uma reescrita por item.
- Correção em streaming.
- Repetição espaçada (módulo 4; a leitura entrou como módulo 3, ver `2026-11-10-parlo-leitura-design.md`).
- Voz e pronúncia.
