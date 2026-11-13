# Avaliação da análise de turnos

## O que mede

Cada um dos 20 casos em `backend/evals/cases.yaml` é uma frase de aprendiz de inglês enviada ao
mesmo prompt de análise usado em produção (`analysis_system`). Para cada caso o runner compara a
resposta do modelo com o esperado e reporta:

- **Acurácia de word_usage:** fração das palavras-alvo classificadas com o status esperado
  (`used_correctly`, `used_incorrectly`, `not_used`).
- **Recall de must_flag:** fração dos trechos com erro que aparecem em algum `original` das correções.
- **Falso positivo:** fração das frases sem erro (`must_flag` vazio) em que o modelo sugeriu alguma correção.

É uma medição, não um gate: a execução sempre termina com código 0 (exceto se faltar a chave).

## Regra de rótulo

O `expected_usage` segue uma regra única: erro na forma, no tempo verbal, na concordância ou na
preposição regida da própria palavra-alvo vale `used_incorrectly`; erro em outro ponto da frase
vale `used_correctly` (a correção ainda deve aparecer em `must_flag`). Uma métrica sem casos
pontuáveis aparece como `n/a`, nunca como 100%.

## Como rodar

Exige `ANTHROPIC_API_KEY` no ambiente (a execução gasta créditos da API):

```
docker compose run --rm -e ANTHROPIC_API_KEY backend uv run python -m evals.run --model <id>
```

## Resultados

| data | modelo | acurácia word_usage | recall must_flag | falso positivo |
| --- | --- | --- | --- | --- |

## Evals da escrita

Os 12 casos de `backend/evals/writing_cases.yaml` rodam o mesmo prompt de correção usado em
produção (`writing_system` e `writing_messages`, sem tentativa anterior) e o schema
`WritingFeedback`, sem banco. Cada caso traz `level`, `scenario_id` (um cenário de
`scenarios.yaml`), `item_kind` (`sentence` ou `task`), `target_words`, `text`, `expected_verdict`,
`expected_usage` e `must_flag`. A cobertura: 4 frases corretas, 4 frases com erro na palavra-alvo,
2 tarefas corretas e 2 tarefas com erro em outro ponto e uso certo das palavras (a regra de
rótulo acima vale igual).

Métricas:

- **Acerto do veredito:** fração dos casos em que `verdict` coincide com `expected_verdict`.
- **Acurácia de word_usage:** igual à da conversa.
- **Recall de must_flag:** igual ao da conversa.

```
docker compose run --rm -e ANTHROPIC_API_KEY backend uv run python -m evals.run --model <id> --suite writing
```

`--suite` aceita `conversation` (padrão), `writing` e `gloss`.

| data | modelo | acerto do veredito | acurácia word_usage | recall must_flag |
| --- | --- | --- | --- | --- |

## Evals do glossário

Os 12 casos de `backend/evals/gloss_cases.yaml` rodam o mesmo prompt do glossário de leitura em
produção (`gloss_system` e `gloss_messages`) com o schema `PageGlossary`, sem banco. Cada caso é um
trecho curto em inglês (`text`) com uma palavra ambígua (`form`) e a lista `accepted` de trechos em
português. Os pares cobrem `bank` (margem e banco), `bark` (latir e casca), `light` (luz e leve),
`match` (fósforo e partida), `fair` (justo e feira) e `spring` (primavera e nascente).

Métrica:

- **Acerto do significado:** fração dos casos em que o `meaning_pt` da forma contém algum trecho de
  `accepted`, sem diferenciar maiúsculas. Forma ausente na resposta conta como erro.

```
docker compose run --rm -e ANTHROPIC_API_KEY backend uv run python -m evals.run --model <id> --suite gloss
```

| data | modelo | acerto do significado |
| --- | --- | --- |
