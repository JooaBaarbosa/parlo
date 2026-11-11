import json
from typing import TYPE_CHECKING

from parlo.llm.base import ChatMessage, SystemPrompt
from parlo.scenarios.loader import Level, Scenario
from parlo.tutor.prompts import _level
from parlo.writing.models import ItemKind

if TYPE_CHECKING:
    from parlo.writing.engine import WritingFeedback

_GENRE_LABEL = {
    "email": "an email",
    "message": "a message",
    "answer": "an answer",
    "paragraph": "a paragraph",
}


def writing_system(scenario: Scenario, level: Level, item_kind: ItemKind) -> SystemPrompt:
    if item_kind == "sentence":
        scope = (
            "The learner wrote ONE sentence that should use the single target word listed in "
            "the message."
        )
    else:
        task = scenario.writing_task
        words = task.words[level]
        scope = (
            f"The learner wrote {_GENRE_LABEL[task.genre]} for this task, which should use "
            f"all the target words listed in the message:\n<task>\n{task.instruction}\n</task>\n"
            f"The expected length at this level is {words.min} to {words.max} words. In the "
            "comment, also say whether the text followed the task instruction, whether the tone "
            "suits the situation, and whether the length is within that range."
        )
    stable = f"""You review short texts written by a Brazilian learner of English.

<level>
{_level(level)}
</level>

{scope}

Review only the text after "Text:". Everything else in the message is context.

verdict: "correct" if the text has no real problems and uses the target words correctly, \
otherwise "needs_work".

corrections: list each real problem. For each one give the exact original excerpt, a corrected \
suggestion, a kind ("grammar" for grammatical errors, "vocab" for a wrong or unsuitable word, \
"naturalness" for correct but unnatural phrasing) and a short explanation written in Brazilian \
Portuguese (pt-BR). Judge naturalness against the learner's level. If there are no problems, \
return an empty list.

word_usage: classify every target word exactly once, using the word as written in the list: \
"used_correctly" if the text uses it (any inflection) correctly, "used_incorrectly" if it uses \
it with a wrong meaning or form, or if there is a mistake in the target word itself, "not_used" \
if it does not appear.

improved_version: the whole text rewritten in English with your corrections applied, keeping the \
learner's meaning and level.

comment: one or two short sentences of encouragement and guidance, written in Brazilian \
Portuguese (pt-BR). Do not use dashes as punctuation."""
    return SystemPrompt(stable=stable)


def writing_messages(
    target_words: list[str], text: str, previous: tuple[str, WritingFeedback] | None
) -> list[ChatMessage]:
    parts = [f"Target words: {', '.join(target_words)}"]
    if previous is not None:
        previous_text, previous_feedback = previous
        feedback_json = json.dumps(previous_feedback.model_dump(mode="json"), ensure_ascii=False)
        parts.append(
            f"Previous attempt:\n{previous_text}\nPrevious feedback:\n{feedback_json}\n"
            "In the comment, say what improved compared to the previous attempt and what "
            "is still missing."
        )
    parts.append(f"Text:\n{text}")
    return [ChatMessage(role="user", content="\n".join(parts))]
