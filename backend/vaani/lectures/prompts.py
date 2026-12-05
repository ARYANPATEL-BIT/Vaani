"""Stage 1 (structure): its prompt and its answer's shape, plus the helpers
every stage's prompt shares. Stage 2's are in judge.py, stage 3's in notes.py.

Each answer's shape is a pydantic model. The same model does two jobs:
  * `model_json_schema()` turns it into a JSON Schema, a standard way of
    writing "an object with these fields of these types", which is pasted
    into the prompt so the model knows exactly what to return;
  * `model_validate_json()` checks the reply against it, so a reply with a
    missing field or a wrong type is caught here, not later as a crash.
One definition, so the prompt and the check can never disagree.

The model is asked for segment IDS only, never for quotes or minutes: the
quotes shown come from our own transcript, and every number is computed in
code (metrics.py).
"""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict

from vaani.providers.base import Message


class Strict(BaseModel):
    # An unexpected field is a sign the model misread the schema: reject it.
    model_config = ConfigDict(extra="forbid")


class Label(Strict):
    segment_id: int
    topic_idx: int  # an index into the planned topics, or -1: none of them


class QaPair(Strict):
    question_segment_ids: list[int]
    answer_segment_ids: list[int]
    outcome: Literal["answered", "deferred", "no_answer"]
    topic_idx: int  # the planned topic the question is about, or -1


class Structure(Strict):
    labels: list[Label]
    qa_pairs: list[QaPair]
    # Indexes into the carried-over open questions this part addresses.
    addressed_open_items: list[int]


def lines(segments: list[dict]) -> str:
    """The transcript as the model sees it: one `[id] text` line a segment."""
    return "\n".join(f"[{s['id']}] {s['text']}" for s in segments)


def schema(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), separators=(",", ":"))


def structure_messages(
    topics: list[dict], segments: list[dict], open_items: list[str]
) -> list[Message]:
    planned = "\n".join(f"{t['idx']}: {t['name']}" for t in topics)
    carried = (
        "\n".join(f"{i}: {text}" for i, text in enumerate(open_items))
        if open_items
        else "(none)"
    )
    system = (
        "You map the structure of a classroom session transcript. You do not "
        "judge or comment on the teaching: only say what is where. The "
        "transcript may be in Hindi, English or a mix of both, in Devanagari "
        "or Latin script. There are no speaker labels.\n\n"
        f"Planned topics (index: name):\n{planned}\n\n"
        "Each transcript line is `[segment_id] text`.\n\n"
        "1. labels: give EVERY segment id exactly one topic_idx: the index of "
        "the planned topic that segment teaches, explains, gives an example "
        "of, or asks or answers a question about; or -1 if it is about none "
        "of them (greetings, attendance, announcements, discipline, unrelated "
        "talk). A sentence that continues an explanation belongs to the same "
        "topic as the sentence before it.\n\n"
        "2. qa_pairs: every real question asked: from a student, or from the "
        "teacher to the class when an answer from the class is expected. Skip "
        "rhetorical questions the teacher asks and answers as part of the "
        "explanation. For each give question_segment_ids (the segment(s) "
        "holding the question); answer_segment_ids (the segment(s) with the "
        "answer or the deferral; empty for no_answer); outcome: answered (an "
        "answer was given), deferred (the answer was postponed, e.g. 'I will "
        "tell you tomorrow', 'we will cover it next class', 'baad mein "
        "bataunga', 'kal batayenge') or no_answer (neither); and topic_idx: "
        "the planned topic the question is about, or -1.\n\n"
        "3. addressed_open_items: open questions carried over from earlier "
        f"sessions of this class (index: question):\n{carried}\n"
        "List the index of each one this transcript answers; empty if none.\n\n"
        "Use only segment ids that appear in the transcript. Reply with JSON "
        "only, no prose and no code fences, matching this JSON Schema:\n"
        f"{schema(Structure)}"
    )
    return [Message("system", system), Message("user", lines(segments))]


def retry_message(error: str) -> Message:
    """The one retry: the same request plus why the first reply failed."""
    return Message(
        "user",
        f"Your previous reply was not valid ({error}). Reply again with JSON "
        "only, matching the schema exactly.",
    )
