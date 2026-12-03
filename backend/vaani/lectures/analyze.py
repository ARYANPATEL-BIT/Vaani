"""Lecture analysis: the transcript and the plan in, the report out.

Runs once per lecture, after `finish` and after every chunk is done or
failed (transcribe.py starts it). The six steps of the design (LLD section 7):

  1 timing and dead time         code     metrics.timing
  2 topic of each segment        model    one request per window
  3 minutes and coverage         code     metrics.topic_minutes
  4 questions and their outcome  model    one request per window
  5 open items                   code     deferred questions, plus those
                                          carried from earlier lectures
  6 evidence check               code     metrics.check_labels / check_question

plus raised voice (code, metrics.raised_voice) and untranscribed gaps.

A model reply is parsed and validated against its pydantic shape
(prompts.py). An invalid reply gets ONE retry with the error attached; a
second failure fails that step only: the report says which section is
missing (report["errors"]) and every other section is still filled in.
"""

import asyncio
import json
import logging
from contextlib import aclosing
from time import perf_counter

from pydantic import BaseModel, ValidationError

from vaani.config import LectureSettings, Settings
from vaani.lectures import metrics, prompts
from vaani.lectures.store import LectureStore
from vaani.providers.base import LLMProvider, Message, ProviderError
from vaani.providers.chain import build_chain
from vaani.spend import RequestCap, SpendCapExceededError

log = logging.getLogger("vaani.lectures.analyze")


def build_analysis_llm(settings: Settings, cap: RequestCap) -> LLMProvider:
    """The provider [lecture].analysis_provider names, from its [llm.<name>]
    settings, with [lecture].analysis_timeout_s as its timeout.

    Built by the existing build_chain on a COPY of the settings whose
    provider_order is that one name: no new provider code, the same key
    check at startup, and the same spend cap as the conversation.
    """
    name = settings.lecture.analysis_provider
    llm = settings.llm.model_copy(deep=True)
    llm.provider_order = [name]
    getattr(llm, name).timeout_s = settings.lecture.analysis_timeout_s
    return build_chain(settings.model_copy(update={"llm": llm}), cap)


class StepFailed(Exception):
    """A model step could not produce a valid answer. Message is for the
    report: it names what failed, never a key or the transcript."""


class Cancelled(Exception):
    """The lecture was deleted, or the server is stopping."""


class Analyzer:
    def __init__(
        self, store: LectureStore, cfg: LectureSettings, llm: LLMProvider | None
    ) -> None:
        self._store = store
        self._cfg = cfg
        self._llm = llm  # None: [llm].enabled is false; model steps then fail

    async def run(self, lecture_id: str, cancel: asyncio.Event) -> None:
        """Analyse one lecture and store its report (status ready), or mark
        it failed. Never raises, except asyncio.CancelledError."""
        started = perf_counter()
        try:
            report = await self._report(lecture_id, cancel)
        except Cancelled:
            log.info("lecture %s: analysis cancelled", lecture_id)
            return
        except Exception as exc:  # anything unexpected: the job says so
            log.exception("lecture %s: analysis failed", lecture_id)
            await self._store.set_status(
                lecture_id, "failed", f"analysis failed: {exc}"
            )
            return
        await self._store.set_status(
            lecture_id, "ready", report_json=json.dumps(report)
        )
        log.info(
            "lecture %s: report ready in %.0f ms (%d section errors, %d dropped)",
            lecture_id,
            (perf_counter() - started) * 1000,
            len(report["errors"]),
            report["dropped_findings"],
        )

    async def _report(self, lecture_id: str, cancel: asyncio.Event) -> dict:
        lecture = await self._store.lecture(lecture_id)
        if lecture is None:
            raise Cancelled  # deleted before we began
        topics = await self._store.topics(lecture_id)
        segments = await self._store.segments(lecture_id)
        chunks = await self._store.chunks(lecture_id)
        cfg = self._cfg
        errors: dict[str, str] = {}
        dropped = 0

        # 1. Timing and dead time.
        report: dict = {"timing": metrics.timing(lecture, segments, cfg)}
        groups = metrics.windows(segments, cfg.window_minutes)

        # 2 + 3. Topic labels per window (model), minutes and coverage (code).
        labels: dict[int, int] = {}
        try:
            for group in groups:
                answer = await self._ask(
                    prompts.topic_messages(topics, group),
                    prompts.TopicLabels,
                    cancel,
                )
                kept, lost = metrics.check_labels(
                    [(x.segment_id, x.topic_idx) for x in answer.labels],
                    {s["id"] for s in group},
                    len(topics),
                )
                labels.update(kept)
                dropped += lost
            rows, coverage, off_topic = metrics.topic_minutes(
                topics, labels, segments, cfg
            )
            report |= {
                "topics": rows,
                "coverage": coverage,
                "off_topic_minutes": off_topic,
            }
        except StepFailed as exc:
            errors["topics"] = str(exc)
            report |= {"topics": None, "coverage": None, "off_topic_minutes": None}

        # 4 + 5. Questions per window (model); open items (code).
        carried = await self._carried_items(lecture)
        questions: list[dict] = []
        addressed: set[int] = set()
        try:
            texts = [item["text"] for item in carried]
            for group in groups:
                answer = await self._ask(
                    prompts.question_messages(group, texts), prompts.Questions, cancel
                )
                window_ids = {s["id"] for s in group}
                for q in answer.questions:
                    if not metrics.check_question(q, window_ids):  # 6. evidence
                        dropped += 1
                        continue
                    questions.append(_question_row(q, group))
                for i in answer.addressed_open_items:
                    if 0 <= i < len(carried):
                        addressed.add(i)
                    else:
                        dropped += 1
            report["questions"] = questions
            report["open_items"] = _open_items(
                lecture_id, questions, carried, addressed, segments
            )
        except StepFailed as exc:
            errors["questions"] = str(exc)
            report |= {"questions": None, "open_items": None}

        report["raised_voice"] = metrics.raised_voice(segments, cfg.loud_db_over_median)
        report["gaps_not_transcribed"] = metrics.gaps(chunks, cfg.chunk_seconds)
        report["dropped_findings"] = dropped
        report["errors"] = errors
        if dropped:
            log.warning("lecture %s: evidence check dropped %d", lecture_id, dropped)
        return report

    async def _carried_items(self, lecture: dict) -> list[dict]:
        """Open (deferred) questions from earlier lectures of the same class.

        Reports are read oldest first, and a later report's status for an
        item overrides an earlier one's, so an item closed in between stays
        closed. Each item keeps its question's text for the prompt.
        """
        latest: dict[tuple, dict] = {}
        for row in await self._store.earlier_reports(
            lecture["owner_email"],
            lecture["subject"],
            lecture["audience"],
            lecture["created_at"],
        ):
            for item in json.loads(row["report_json"]).get("open_items") or []:
                key = (item["from_lecture_id"], tuple(item["question_segment_ids"]))
                latest[key] = item
        return [item for item in latest.values() if item["status"] == "open"]

    async def _ask(
        self, messages: list[Message], shape: type[BaseModel], cancel: asyncio.Event
    ):
        """One model request, parsed into `shape`; one retry if invalid."""
        if self._llm is None:
            raise StepFailed("no language model: [llm].enabled is false")
        reply = await self._complete(messages, cancel)
        try:
            return shape.model_validate_json(_json_part(reply))
        except ValidationError as exc:
            log.warning("invalid %s reply, retrying once", shape.__name__)
            first_error = _short(exc)
        retry = [
            *messages,
            Message("assistant", reply),
            prompts.retry_message(first_error),
        ]
        reply = await self._complete(retry, cancel)
        try:
            return shape.model_validate_json(_json_part(reply))
        except ValidationError as exc:
            raise StepFailed(
                f"the model's {shape.__name__} reply was invalid twice: {_short(exc)}"
            ) from exc

    async def _complete(self, messages: list[Message], cancel: asyncio.Event) -> str:
        """The whole streamed reply as one string."""
        started = perf_counter()
        parts: list[str] = []
        try:
            async with aclosing(self._llm.stream(messages, cancel)) as chunks:
                async for chunk in chunks:
                    parts.append(chunk.text)
        except (ProviderError, SpendCapExceededError) as exc:
            raise StepFailed(f"language model request failed: {exc}") from exc
        if cancel.is_set():
            raise Cancelled  # a cancelled stream simply ends early
        log.info(
            "analysis request answered in %.0f ms", (perf_counter() - started) * 1000
        )
        return "".join(parts)


def _json_part(reply: str) -> str:
    """The reply from its first { to its last }: drops a ```json fence or a
    sentence around the object, which models add despite being told not to."""
    start, end = reply.find("{"), reply.rfind("}")
    return reply[start : end + 1] if 0 <= start < end else reply


def _short(exc: ValidationError) -> str:
    """The first problem pydantic found, without echoing the reply's text."""
    first = exc.errors(include_input=False)[0]
    where = ".".join(str(p) for p in first["loc"]) or "reply"
    return f"{where}: {first['msg']}"


def _question_row(q: prompts.Question, group: list[dict]) -> dict:
    by_id = {s["id"]: s for s in group}
    return {
        "outcome": q.outcome,
        "asked_by": q.asked_by,
        "asked_by_is_guess": True,  # no diarization in v1: the model's guess
        "question_segment_ids": q.question_segment_ids,
        "answer_segment_ids": q.answer_segment_ids,
        "at_ms": by_id[q.question_segment_ids[0]]["start_ms"],
    }


def _open_items(
    lecture_id: str,
    questions: list[dict],
    carried: list[dict],
    addressed: set[int],
    segments: list[dict],
) -> list[dict]:
    """Carried items (closed if this lecture addressed them), then this
    lecture's own deferred questions, open until a later lecture closes them.

    Each item keeps its question's words, copied from OUR transcript (never
    the model's text): a later lecture's prompt shows them to the model.
    """
    text = {s["id"]: s["text"] for s in segments}
    items = [
        {**item, "status": "closed", "closed_in": lecture_id}
        if i in addressed
        else item
        for i, item in enumerate(carried)
    ]
    items += [
        {
            "from_lecture_id": lecture_id,
            "question_segment_ids": q["question_segment_ids"],
            "text": " ".join(text[i] for i in q["question_segment_ids"]),
            "status": "open",
        }
        for q in questions
        if q["outcome"] == "deferred"
    ]
    return items
