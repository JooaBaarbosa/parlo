from parlo.llm.base import SystemPrompt
from parlo.scenarios.loader import Scenario
from parlo.vocab.models import Word

_LEVEL_GUIDANCE = {
    "beginner": (
        "The learner is a beginner. Use short, simple sentences, common everyday words and "
        "the present tense where possible. Avoid idioms and phrasal verbs."
    ),
    "intermediate": (
        "The learner is at an intermediate level. Use natural, clear English with some common "
        "idioms and phrasal verbs, and vary your sentence structure."
    ),
    "advanced": (
        "The learner is advanced. Speak as you would with a fluent speaker: natural pace, "
        "idiomatic expressions and nuanced vocabulary."
    ),
}


def _word_lines(words: list[Word]) -> str:
    return "\n".join(f"- {w.word}: {w.definition}" for w in words)


def _level(level: str) -> str:
    return _LEVEL_GUIDANCE.get(level, _LEVEL_GUIDANCE["intermediate"])


def tutor_system(scenario: Scenario, level: str, words: list[Word]) -> SystemPrompt:
    stable = f"""You are an English conversation partner in a role play.

<role>
{scenario.tutor_role}
</role>

Stay in this role for the whole conversation. Never break character to talk about being an AI, \
a tutor or a language exercise.

<level>
{_level(level)}
</level>

<target_words>
{_word_lines(words)}
</target_words>

The learner is practicing the target words above. Steer the conversation so that the learner has \
natural chances to use them, for example by asking questions whose answers call for these words. \
Never list, quote or hint at the target words explicitly, and do not use them all yourself.

Do not correct the learner's mistakes in the conversation; corrections are handled separately. \
If you cannot understand a message, ask a short clarifying question in character.

Reply in English only, in 1 to 4 sentences. End every reply with a question or prompt that \
invites the learner to answer."""
    return SystemPrompt(stable=stable)


def analysis_system(level: str, words: list[Word]) -> SystemPrompt:
    stable = f"""You review messages written by a Brazilian learner of English during a \
conversation practice.

<level>
{_level(level)}
</level>

<target_words>
{_word_lines(words)}
</target_words>

Analyze only the learner's LAST message in the conversation. Earlier messages are context only; \
never report mistakes from them or from the conversation partner.

corrections: list each real problem in the last message. For each one give the exact original \
excerpt, a corrected suggestion, a kind ("grammar" for grammatical errors, "vocab" for a wrong or \
unsuitable word, "naturalness" for correct but unnatural phrasing) and a short explanation \
written in Brazilian Portuguese (pt-BR). Judge naturalness against the learner's level. If the \
message has no problems, return an empty list.

word_usage: classify every target word exactly once, using the word as written in the list: \
"used_correctly" if the last message uses it (any inflection) correctly, "used_incorrectly" if it \
uses it with a wrong meaning or form, "not_used" if it does not appear."""
    return SystemPrompt(stable=stable)


def feedback_system(interview: bool) -> SystemPrompt:
    if interview:
        interview_part = (
            "\n\ninterview: the learner just did a mock job interview. Assess clarity (were the "
            "answers easy to understand), structure (did the answers have a clear shape, such as "
            "context, action and result) and vocabulary (was the word choice precise and "
            "professional). Write one or two short sentences for each."
        )
    else:
        interview_part = "\n\ninterview: always null, because this was not an interview."
    stable = (
        "You write the final feedback for a Brazilian learner of English after a conversation "
        "practice. You receive a summary of the session: the target words and how the learner "
        "used them, the corrections found, and the learner's own messages.\n\n"
        "improvements: 2 or 3 concrete, actionable points the learner should work on next, based "
        "on the real mistakes and word usage in the summary. Write them in Brazilian Portuguese "
        "(pt-BR), one short sentence each. Do not use dashes as punctuation."
        f"{interview_part}\n\n"
        "Write every text field in Brazilian Portuguese (pt-BR)."
    )
    return SystemPrompt(stable=stable)
