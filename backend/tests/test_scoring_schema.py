"""The interview scoring request's JSON-mode schema (interviews/scoring_schema.py).

A drift test, the way tests/test_analysis_json.py checks Observe's stages: the
hand-written schema must have the same fields, required fields and types as
the shape the PROMPT describes, prompts.list_schema("answers", AnswerResult).
The one intended difference, the enum on a key point's result, is set aside
and checked on its own: it must be exactly scoring.VALUE's keys. And the
scoring request really sends the schema.
"""

import asyncio
import copy
import json

from tests.interview_fakes import caller
from tests.test_analysis_json import no_refs, skeleton
from tests.test_interview_scoring import CFG, LINES, answer, entry, question
from vaani.interviews import scoring
from vaani.interviews.scoring_schema import SCORING
from vaani.lectures.prompts import list_schema


def test_the_scoring_schema_matches_the_prompts_shape() -> None:
    shown = json.loads(list_schema("answers", scoring.AnswerResult))
    hand = copy.deepcopy(SCORING)
    point = hand["properties"]["answers"]["items"]["properties"]["points"]["items"]
    enum = point["properties"]["result"].pop("enum")
    assert skeleton(hand, {}) == skeleton(shown, shown.get("$defs", {}))
    assert sorted(enum) == sorted(scoring.VALUE)  # covered, partly, missed
    assert no_refs(SCORING)


def test_the_scoring_request_sends_the_schema() -> None:
    reply = json.dumps(
        {"answers": [entry(0, [(0, "covered", ["keeps moving"]), (1, "missed", [])])]}
    )
    model, llm = caller([reply])
    asyncio.run(
        scoring.score(
            model, [question(0)], {0: answer(text="it keeps moving")}, "en",
            LINES, CFG, asyncio.Event(),
        )
    )  # fmt: skip
    assert llm.schemas == [SCORING]
