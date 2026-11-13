"""Avaliação de turnos, escrita e glossário: `python -m evals.run --model <id> [--suite ...]`.

`--suite conversation` (padrão) avalia a análise de turnos; `--suite writing` avalia a correção
da escrita; `--suite gloss` avalia o significado do glossário de leitura.

É uma medição, não um gate: o processo sai com código 0 sempre que a execução termina.
"""

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from parlo.config import Settings
from parlo.llm.base import ChatMessage, LLMClient, LLMError
from parlo.reading.glossary import GLOSS_MAX_TOKENS, PageGlossary, gloss_messages, gloss_system
from parlo.reading.words import normalize
from parlo.scenarios.loader import Scenario, load_scenarios
from parlo.tutor.analysis import TurnAnalysis, normalize_word_usage
from parlo.tutor.engine import ANALYSIS_MAX_TOKENS
from parlo.tutor.prompts import analysis_system
from parlo.vocab.models import Word
from parlo.writing.engine import WRITING_FEEDBACK_MAX_TOKENS, WritingFeedback
from parlo.writing.prompts import writing_messages, writing_system

CASES_PATH = Path(__file__).parent / "cases.yaml"
WRITING_CASES_PATH = Path(__file__).parent / "writing_cases.yaml"
GLOSS_CASES_PATH = Path(__file__).parent / "gloss_cases.yaml"
Suite = Literal["conversation", "writing", "gloss"]


@dataclass(frozen=True)
class CaseScore:
    id: str
    usage_correct: int
    usage_total: int
    flag_hit: int
    flag_total: int
    false_positive: bool


@dataclass(frozen=True)
class Summary:
    usage_accuracy: float | None
    flag_recall: float | None
    false_positive_rate: float | None


def score_case(case: dict[str, Any], analysis: TurnAnalysis) -> CaseScore:
    targets = {w: i for i, w in enumerate(case["target_words"])}
    status_by_id = {e["word_id"]: e["status"] for e in normalize_word_usage(analysis, targets)}
    expected: dict[str, str] = case["expected_usage"]
    usage_correct = sum(1 for w, i in targets.items() if status_by_id[i] == expected[w])
    originals = [c.original.lower() for c in analysis.corrections]
    must_flag: list[str] = case["must_flag"]
    flag_hit = sum(1 for m in must_flag if any(m.lower() in o for o in originals))
    return CaseScore(
        id=case["id"],
        usage_correct=usage_correct,
        usage_total=len(targets),
        flag_hit=flag_hit,
        flag_total=len(must_flag),
        false_positive=not must_flag and bool(analysis.corrections),
    )


def _ratio(num: int, den: int) -> float | None:
    """None when there is nothing to score (rendered as n/a, never as 100%)."""
    return num / den if den else None


def summarize(scores: list[CaseScore]) -> Summary:
    clean = [s for s in scores if s.flag_total == 0]
    return Summary(
        usage_accuracy=_ratio(
            sum(s.usage_correct for s in scores), sum(s.usage_total for s in scores)
        ),
        flag_recall=_ratio(sum(s.flag_hit for s in scores), sum(s.flag_total for s in scores)),
        false_positive_rate=_ratio(sum(1 for s in clean if s.false_positive), len(clean)),
    )


def _transient_words(case: dict[str, Any]) -> list[Word]:
    # Not persisted: only the fields the analysis prompt reads need real values.
    return [
        Word(word=w, level=case["level"], definition="(no definition in eval)")
        for w in case["target_words"]
    ]


async def run_case(llm: LLMClient, model: str, case: dict[str, Any]) -> TurnAnalysis:
    analysis, _usage = await llm.structured(
        model=model,
        system=analysis_system(case["level"], _transient_words(case)),
        messages=[ChatMessage(role="user", content=case["user_text"])],
        schema=TurnAnalysis,
        max_tokens=ANALYSIS_MAX_TOKENS,
    )
    return analysis


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}%"


@dataclass(frozen=True)
class WritingCaseScore:
    id: str
    verdict_correct: bool
    usage_correct: int
    usage_total: int
    flag_hit: int
    flag_total: int


@dataclass(frozen=True)
class WritingSummary:
    verdict_accuracy: float | None
    usage_accuracy: float | None
    flag_recall: float | None


def score_writing_case(case: dict[str, Any], feedback: WritingFeedback) -> WritingCaseScore:
    targets = {w: i for i, w in enumerate(case["target_words"])}
    status_by_id = {e["word_id"]: e["status"] for e in normalize_word_usage(feedback, targets)}
    expected: dict[str, str] = case["expected_usage"]
    usage_correct = sum(1 for w, i in targets.items() if status_by_id[i] == expected[w])
    originals = [c.original.lower() for c in feedback.corrections]
    must_flag: list[str] = case["must_flag"]
    flag_hit = sum(1 for m in must_flag if any(m.lower() in o for o in originals))
    return WritingCaseScore(
        id=case["id"],
        verdict_correct=feedback.verdict == case["expected_verdict"],
        usage_correct=usage_correct,
        usage_total=len(targets),
        flag_hit=flag_hit,
        flag_total=len(must_flag),
    )


def summarize_writing(scores: list[WritingCaseScore]) -> WritingSummary:
    return WritingSummary(
        verdict_accuracy=_ratio(sum(1 for s in scores if s.verdict_correct), len(scores)),
        usage_accuracy=_ratio(
            sum(s.usage_correct for s in scores), sum(s.usage_total for s in scores)
        ),
        flag_recall=_ratio(sum(s.flag_hit for s in scores), sum(s.flag_total for s in scores)),
    )


async def run_writing_case(
    llm: LLMClient, model: str, case: dict[str, Any], scenarios: dict[str, Scenario]
) -> WritingFeedback:
    feedback, _usage = await llm.structured(
        model=model,
        system=writing_system(scenarios[case["scenario_id"]], case["level"], case["item_kind"]),
        messages=writing_messages(case["target_words"], case["text"], None),
        schema=WritingFeedback,
        max_tokens=WRITING_FEEDBACK_MAX_TOKENS,
    )
    return feedback


async def _run_writing_suite(llm: LLMClient, model: str) -> None:
    cases: list[dict[str, Any]] = yaml.safe_load(WRITING_CASES_PATH.read_text(encoding="utf-8"))
    scenarios = load_scenarios(Settings().scenarios_path)
    scores: list[WritingCaseScore] = []
    for case in cases:
        try:
            feedback = await run_writing_case(llm, model, case, scenarios)
        except LLMError as exc:
            print(f"{case['id']}: ERRO ({exc})")
            continue
        s = score_writing_case(case, feedback)
        scores.append(s)
        verdict = "ok" if s.verdict_correct else "errado"
        print(
            f"{s.id}: veredito {verdict} word_usage {s.usage_correct}/{s.usage_total} "
            f"must_flag {s.flag_hit}/{s.flag_total}"
        )
    total = summarize_writing(scores)
    print(f"\nModelo: {model}  casos avaliados: {len(scores)}/{len(cases)}")
    print(f"Acerto do veredito: {_pct(total.verdict_accuracy)}")
    print(f"Acurácia word_usage: {_pct(total.usage_accuracy)}")
    print(f"Recall must_flag: {_pct(total.flag_recall)}")


@dataclass(frozen=True)
class GlossCaseScore:
    id: str
    correct: bool


@dataclass(frozen=True)
class GlossSummary:
    accuracy: float | None


def score_gloss_case(case: dict[str, Any], glossary: PageGlossary) -> GlossCaseScore:
    form = normalize(case["form"])
    accepted: list[str] = [a.lower() for a in case["accepted"]]
    meanings = [e.meaning_pt.lower() for e in glossary.entries if normalize(e.form) == form]
    # A form missing from the answer has no meaning to match, so the case is wrong.
    return GlossCaseScore(id=case["id"], correct=any(a in m for m in meanings for a in accepted))


def summarize_gloss(scores: list[GlossCaseScore]) -> GlossSummary:
    return GlossSummary(accuracy=_ratio(sum(1 for s in scores if s.correct), len(scores)))


async def run_gloss_case(llm: LLMClient, model: str, case: dict[str, Any]) -> PageGlossary:
    glossary, _usage = await llm.structured(
        model=model,
        system=gloss_system(),
        messages=gloss_messages(case["text"], [case["form"]]),
        schema=PageGlossary,
        max_tokens=GLOSS_MAX_TOKENS,
    )
    return glossary


async def _run_gloss_suite(llm: LLMClient, model: str) -> None:
    cases: list[dict[str, Any]] = yaml.safe_load(GLOSS_CASES_PATH.read_text(encoding="utf-8"))
    scores: list[GlossCaseScore] = []
    for case in cases:
        try:
            glossary = await run_gloss_case(llm, model, case)
        except LLMError as exc:
            print(f"{case['id']}: ERRO ({exc})")
            continue
        s = score_gloss_case(case, glossary)
        scores.append(s)
        print(f"{s.id}: {'ok' if s.correct else 'errado'}")
    total = summarize_gloss(scores)
    print(f"\nModelo: {model}  casos avaliados: {len(scores)}/{len(cases)}")
    print(f"Acerto do significado: {_pct(total.accuracy)}")


async def main_async(model: str, suite: Suite = "conversation") -> None:
    import anthropic

    from parlo.llm.anthropic_client import AnthropicLLM

    llm = AnthropicLLM(anthropic.AsyncAnthropic(max_retries=2))
    if suite == "writing":
        await _run_writing_suite(llm, model)
        return
    if suite == "gloss":
        await _run_gloss_suite(llm, model)
        return
    cases: list[dict[str, Any]] = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))
    scores: list[CaseScore] = []
    for case in cases:
        try:
            analysis = await run_case(llm, model, case)
        except LLMError as exc:
            print(f"{case['id']}: ERRO ({exc})")
            continue
        s = score_case(case, analysis)
        scores.append(s)
        fp = " falso-positivo" if s.false_positive else ""
        print(
            f"{s.id}: word_usage {s.usage_correct}/{s.usage_total} "
            f"must_flag {s.flag_hit}/{s.flag_total}{fp}"
        )
    total = summarize(scores)
    print(f"\nModelo: {model}  casos avaliados: {len(scores)}/{len(cases)}")
    print(f"Acurácia word_usage: {_pct(total.usage_accuracy)}")
    print(f"Recall must_flag: {_pct(total.flag_recall)}")
    print(f"Falso positivo: {_pct(total.false_positive_rate)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Avalia turnos, escrita e glossário de leitura.")
    parser.add_argument("--model", required=True, help="id do modelo Anthropic")
    parser.add_argument(
        "--suite",
        choices=["conversation", "writing", "gloss"],
        default="conversation",
        help="conjunto de casos (padrão: conversation)",
    )
    args = parser.parse_args()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY não definida. Exporte a chave e rode de novo.", file=sys.stderr)
        sys.exit(1)
    asyncio.run(main_async(args.model, args.suite))


if __name__ == "__main__":
    main()
