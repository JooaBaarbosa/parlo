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
