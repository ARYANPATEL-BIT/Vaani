"""The bar every topic is judged against: the owner's expectations, or, when
they left the field empty, one model request that infers them.

Stage 2 judges each topic "for this audience and these expectations". With
no expectations typed, each topic's judge would invent its own bar, and two
topics of one lecture could be judged against different ones. So when the
field is empty, ONE request before stage 2 writes a short expectations text
from the plan alone (title, subject, audience, the planned topics and their
scope notes; never the transcript, so the bar does not bend to what was
said), and every judge then gets that same text.

The reply is JSON-validated with one retry (model.ModelCaller.ask). If it
still fails, the judges get FALLBACK, which asks each to infer a sensible
bar itself, and the report says the expectations were unavailable
(report["expectations"]["text"] is None, report["errors"]["expectations"]).
A text over [lecture].inferred_expectations_max_chars is cut at a word.
"""

import asyncio

from pydantic import Field

from vaani.lectures import prompts
from vaani.lectures.model import ModelCaller, StepFailed
from vaani.lectures.prompts import Strict
from vaani.lectures.sections import excerpt
from vaani.providers.base import Message

# What the judges are told when the inference failed too.
FALLBACK = "not given: infer a sensible bar for this audience and these topics"


class Inferred(Strict):
    expectations: str = Field(min_length=1)


def messages(lecture: dict, topics: list[dict], max_chars: int) -> list[Message]:
    planned = "\n".join(
        f"- {t['name']}"
        + (f" (today's scope: {t['scope_note']})" if t["scope_note"] else "")
        for t in topics
    )
    system = (
        "You set the bar a classroom session will be judged against. From "
        "the plan below only, write what this audience should be able to do "
        "after these topics: plain sentences, specific to the topics, at "
        f"most {max_chars} characters. Respect each topic's scope: a topic "
        "only introduced today needs only that much today.\n\n"
        f"Title: {lecture['title']}\nSubject: {lecture['subject']}\n"
        f"Audience: {lecture['audience']}\nTopics:\n{planned}\n\n"
        f"{prompts.language_rule(lecture)} Reply with JSON only, no prose "
        "and no code fences, matching this "
        f"JSON Schema:\n{prompts.schema(Inferred)}"
    )
    return [Message("system", system), Message("user", "Write the expectations.")]


async def settle(
    caller: ModelCaller,
    lecture: dict,
    topics: list[dict],
    max_chars: int,
    cancel: asyncio.Event,
) -> tuple[dict, str, str | None]:
    """Returns (the report's expectations object, the text every judge gets,
    an error for report["errors"] or None). Typed expectations cost nothing."""
    typed = lecture["expectations"].strip()
    if typed:
        return {"text": typed, "source": "user", "ai_generated": False}, typed, None
    try:
        answer = await caller.ask(
            messages(lecture, topics, max_chars), Inferred, cancel
        )
    except StepFailed as exc:
        unavailable = {"text": None, "source": "ai_inferred", "ai_generated": True}
        return unavailable, FALLBACK, str(exc)
    text = excerpt(answer.expectations, max_chars)
    return {"text": text, "source": "ai_inferred", "ai_generated": True}, text, None
