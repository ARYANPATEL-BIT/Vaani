"""Stage 1, structure: which topic each segment is, the Q&A pairs, and the
topics taught that are not in the plan.

ONE request over the whole transcript when its estimated size is under
[lecture].stage1_max_tokens. The estimate is characters / 4, a common rule
of thumb for English text (a token is roughly four characters); it
undercounts Hindi in Devanagari, which is why the limit leaves wide room
(config.toml). Over the limit, the transcript falls back to the overlapping
windows of metrics.windows, one request each, merged as before: a later
window's label replaces an earlier one, and a question found by two windows
is kept once (metrics.merge_question).

DISCOVERED TOPICS. The model may also name topics that were taught but are
not in the plan (prompts.Structure.new_topics), and label their segments
with numbers after the planned ones. Code then:
  * gives every new name ONE number for the whole lecture: a name already
    found in an earlier window, or equal to a planned topic's name (case
    ignored), keeps that number, so windows cannot split one topic in two;
  * keeps a discovered topic only if its labelled speech adds up to at
    least [lecture].discovered_min_minutes (1.0). A shorter one is a passing
    remark, not a topic: its segments and questions go back to -1 (off
    topic). The kept ones are renumbered in order after the planned topics.

Either way the answer goes through the same evidence check: a label or pair
citing a segment outside its request, or a topic number that is neither
planned nor discovered, is dropped and counted.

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
NOT_A_TOPIC = -2  # fails the evidence check (a topic is -1 or more)


@dataclass
class Found:
    labels: dict[int, int] = field(default_factory=dict)  # segment id -> topic
    questions: list[dict] = field(default_factory=list)  # in time order
    addressed: set[int] = field(default_factory=set)  # carried items answered
    # Topics taught, not in the plan, kept by the minutes rule: topic number
    # len(planned) + position here.
    discovered: list[str] = field(default_factory=list)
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
    planned = len(topics)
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
        # This window's numbers for its new topics -> the lecture's numbers.
        local = {
            planned + k: _number(name, topics, found.discovered)
            for k, name in enumerate(answer.new_topics)
        }

        def renumber(idx: int, local=local) -> int:
            return local.get(idx, NOT_A_TOPIC) if idx >= planned else idx

        ids = {s["id"] for s in group}
        count = planned + len(found.discovered)
        kept, lost = metrics.check_labels(
            [(x.segment_id, renumber(x.topic_idx)) for x in answer.labels], ids, count
        )
        found.labels.update(kept)
        found.dropped += lost
        for q in answer.qa_pairs:
            q = q.model_copy(update={"topic_idx": renumber(q.topic_idx)})
            if not metrics.check_question(q, ids, count):
                found.dropped += 1
                continue
            found.questions = metrics.merge_question(found.questions, _row(q, group))
        for i in answer.addressed_open_items:
            if 0 <= i < len(carried):
                found.addressed.add(i)
            else:
                found.dropped += 1
    found.questions.sort(key=lambda q: q["at_ms"])
    _keep_long_enough(found, segments, planned, cfg.discovered_min_minutes)
    return found


def _number(name: str, topics: list[dict], discovered: list[str]) -> int:
    """The lecture-wide number of a new topic name; adds it if it is new."""
    key = name.strip().casefold()
    for t in topics:
        if t["name"].strip().casefold() == key:
            return t["idx"]  # the model renamed nothing: it is a planned topic
    names = [d.casefold() for d in discovered]
    if key not in names:
        discovered.append(name.strip())
        names.append(key)
    return len(topics) + names.index(key)


def _keep_long_enough(
    found: Found, segments: list[dict], planned: int, min_minutes: float
) -> None:
    """Drop discovered topics with under `min_minutes` of speech: their
    segments and questions become off topic (-1). The rest are renumbered
    planned, planned + 1, ... in the order they were first named."""
    spent: dict[int, int] = {}
    for s in segments:
        idx = found.labels.get(s["id"], -1)
        if idx >= planned:
            spent[idx] = spent.get(idx, 0) + s["end_ms"] - s["start_ms"]
    old_numbers = [
        planned + i
        for i in range(len(found.discovered))
        if spent.get(planned + i, 0) >= min_minutes * metrics.MS_PER_MINUTE
    ]
    new_number = {old: planned + i for i, old in enumerate(old_numbers)}

    def renumber(idx: int) -> int:
        return new_number.get(idx, -1) if idx >= planned else idx

    found.discovered = [found.discovered[old - planned] for old in old_numbers]
    found.labels = {sid: renumber(idx) for sid, idx in found.labels.items()}
    for q in found.questions:
        q["topic_idx"] = renumber(q["topic_idx"])


def _row(q: prompts.QaPair, group: list[dict]) -> dict:
    by_id = {s["id"]: s for s in group}
    return {
        "outcome": OUTCOME_WORDS[q.outcome],
        "topic_idx": q.topic_idx,
        "question_segment_ids": q.question_segment_ids,
        "answer_segment_ids": q.answer_segment_ids,
        "at_ms": by_id[q.question_segment_ids[0]]["start_ms"],
    }
