"""Stage 1, structure: which topic each segment is, and the Q&A pairs.

ONE request over the whole transcript when its estimated size is under
[lecture].stage1_max_tokens. The estimate is characters / 4, a common rule
of thumb for English text (a token is roughly four characters); it
undercounts Hindi in Devanagari, which is why the limit leaves wide room
(config.toml). Over the limit, the transcript falls back to the overlapping
windows of metrics.windows, one request each, merged as before: a later
window's label replaces an earlier one, and a question found by two windows
is kept once (metrics.merge_question).

Either way the answer has the same shape (prompts.Structure) and goes
through the same evidence check: a label or pair citing a segment outside
its request, or a topic that is not planned, is dropped and counted.

No opinions here: stage 1 only says what is where. Judging is stage 2.
"""

import asyncio
import logging
from dataclasses import dataclass, field

from vaani.config import LectureSettings
from vaani.lectures import metrics, prompts
from vaani.lectures.model import ModelCaller

log = logging.getLogger("vaani.lectures.structure")

# The model answers in its own words (prompts.QaPair.outcome); the report
# says only what was found in the recording.
OUTCOME_WORDS = {
    "answered": "answer_found",
    "deferred": "deferred",
    "no_answer": "no_answer_found",
}


@dataclass
class Found:
    labels: dict[int, int] = field(default_factory=dict)  # segment id -> topic
    questions: list[dict] = field(default_factory=list)  # in time order
    addressed: set[int] = field(default_factory=set)  # carried items answered
    dropped: int = 0  # findings the evidence check removed
    requests: int = 0  # 1 (whole transcript) or the number of windows


def estimated_tokens(segments: list[dict]) -> int:
    return len(prompts.lines(segments)) // 4


def groups(segments: list[dict], cfg: LectureSettings) -> list[list[dict]]:
    """[all segments] if they fit in one request, else the windows."""
    if estimated_tokens(segments) < cfg.stage1_max_tokens:
        return [segments]
    return metrics.windows(segments, cfg.window_minutes, cfg.window_overlap_minutes)


async def run(
    caller: ModelCaller,
    topics: list[dict],
    segments: list[dict],
    carried: list[dict],
    cfg: LectureSettings,
    cancel: asyncio.Event,
) -> Found:
    """Stage 1. Raises StepFailed if any request fails twice: a partial
    structure would make every minute after it wrong without saying so."""
    found = Found()
    texts = [item["text"] for item in carried]
    parts = groups(segments, cfg)
    found.requests = len(parts)
    log.info(
        "stage 1: about %d tokens, %d request(s)",
        estimated_tokens(segments),
        len(parts),
    )
    for group in parts:
        answer = await caller.ask(
            prompts.structure_messages(topics, group, texts), prompts.Structure, cancel
        )
        ids = {s["id"] for s in group}
        kept, lost = metrics.check_labels(
            [(x.segment_id, x.topic_idx) for x in answer.labels], ids, len(topics)
        )
        found.labels.update(kept)
        found.dropped += lost
        for q in answer.qa_pairs:
            if not metrics.check_question(q, ids, len(topics)):
                found.dropped += 1
                continue
            found.questions = metrics.merge_question(found.questions, _row(q, group))
        for i in answer.addressed_open_items:
            if 0 <= i < len(carried):
                found.addressed.add(i)
            else:
                found.dropped += 1
    found.questions.sort(key=lambda q: q["at_ms"])
    return found


def _row(q: prompts.QaPair, group: list[dict]) -> dict:
    by_id = {s["id"]: s for s in group}
    return {
        "outcome": OUTCOME_WORDS[q.outcome],
        "topic_idx": q.topic_idx,
        "question_segment_ids": q.question_segment_ids,
        "answer_segment_ids": q.answer_segment_ids,
        "at_ms": by_id[q.question_segment_ids[0]]["start_ms"],
    }
