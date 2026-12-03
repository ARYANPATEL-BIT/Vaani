"""The two language-model prompts lecture analysis uses, and their answers' shapes.

Each answer's shape is a pydantic model. The same model does two jobs:
  * `model_json_schema()` turns it into a JSON Schema, a standard way of
    writing "an object with these fields of these types", which is pasted
    into the prompt so the model knows exactly what to return;
  * `model_validate_json()` checks the reply against it, so a reply with a
    missing field or a wrong type is caught here, not later as a crash.
One definition, so the prompt and the check can never disagree.

The model is asked for segment IDS only, never for quotes or minutes: the
quotes shown come from our own transcript, and every number is computed in
code (analyze.py, metrics.py).
"""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict

from vaani.providers.base import Message


class _Strict(BaseModel):
    # An unexpected field is a sign the model misread the schema: reject it.
    model_config = ConfigDict(extra="forbid")


class Label(_Strict):
    segment_id: int
    topic_idx: int  # an index into the planned topics, or -1: none of them


class TopicLabels(_Strict):
    labels: list[Label]


class Question(_Strict):
    question_segment_ids: list[int]
    asked_by: Literal["student", "teacher", "unknown"]
    answer_segment_ids: list[int]
    outcome: Literal["answered", "deferred", "not_answered"]


class Questions(_Strict):
    questions: list[Question]
    # Indexes into the carried-over open questions this window addresses.
    addressed_open_items: list[int]


def _lines(segments: list[dict]) -> str:
    """The transcript as the model sees it: one `[id] text` line a segment."""
    return "\n".join(f"[{s['id']}] {s['text']}" for s in segments)


def _schema(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), separators=(",", ":"))


def topic_messages(topics: list[dict], segments: list[dict]) -> list[Message]:
    planned = "\n".join(f"{t['idx']}: {t['name']}" for t in topics)
    system = (
        "You label the segments of a classroom lecture transcript with the "
        "planned topic each one belongs to. The transcript may be in Hindi, "
        "English or a mix of both, in Devanagari or Latin script.\n\n"
        f"Planned topics (index: name):\n{planned}\n\n"
        "Each transcript line is `[segment_id] text`. Give EVERY segment id "
        "exactly one topic_idx: the index of the planned topic that segment "
        "teaches, explains, gives an example of, or asks or answers a "
        "question about; or -1 if it is about none of them (greetings, "
        "attendance, announcements, discipline, unrelated talk). Use the "
        "neighbouring segments: a sentence that continues an explanation "
        "belongs to the same topic. Do not invent segment ids.\n\n"
        "Reply with JSON only, no prose and no code fences, matching this "
        f"JSON Schema:\n{_schema(TopicLabels)}"
    )
    return [Message("system", system), Message("user", _lines(segments))]


def question_messages(segments: list[dict], open_items: list[str]) -> list[Message]:
    carried = (
        "\n".join(f"{i}: {text}" for i, text in enumerate(open_items))
        if open_items
        else "(none)"
    )
    system = (
        "You find the questions asked in a part of a classroom lecture "
        "transcript and how each was handled. The transcript may be in Hindi, "
        "English or a mix of both. There are no speaker labels.\n\n"
        "Each transcript line is `[segment_id] text`. A question is a real "
        "request for information or clarification: from a student, or from "
        "the teacher to the class when an answer from the class is expected. "
        "Skip rhetorical questions the teacher asks and answers as part of "
        "the explanation.\n\n"
        "For each question give:\n"
        "- question_segment_ids: the segment(s) holding the question;\n"
        "- asked_by: student, teacher or unknown (your guess from the "
        "wording, e.g. 'sir', 'ma'am' or 'mujhe samajh nahi aaya' suggest a "
        "student);\n"
        "- outcome: answered (an answer was given), deferred (the answer was "
        "postponed, e.g. 'I will tell you tomorrow', 'we will cover it next "
        "class', 'baad mein bataunga', 'kal batayenge'), or not_answered "
        "(neither);\n"
        "- answer_segment_ids: the segment(s) with the answer or the "
        "deferral; empty for not_answered.\n\n"
        "Open questions carried over from earlier lectures of this class "
        f"(index: question):\n{carried}\n"
        "Put in addressed_open_items the index of each carried-over question "
        "this part of the lecture answers; an empty list if none.\n\n"
        "Use only segment ids that appear in the transcript. Reply with JSON "
        "only, no prose and no code fences, matching this JSON Schema:\n"
        f"{_schema(Questions)}"
    )
    return [Message("system", system), Message("user", _lines(segments))]


def retry_message(error: str) -> Message:
    """The one retry: the same request plus why the first reply failed."""
    return Message(
        "user",
        f"Your previous reply was not valid ({error}). Reply again with JSON "
        "only, matching the schema exactly.",
    )
