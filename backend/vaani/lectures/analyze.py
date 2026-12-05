"""Vaani Observe analysis: the transcript and the plan in, the report out.

Runs once per lecture, after `finish` and after every chunk is done or
failed (transcribe.py starts it). Three model stages around one code stage
(LLD section 7, learning doc 30):

  stage 1  structure   model, 1 request    structure.py  topic per segment,
                       (or one per window)               Q&A pairs
  facts                code only           metrics.py    minutes, shares,
                                                         coverage, timeline,
                                                         pauses, late start
  stage 2  judge       model, 1 request    judge.py      per topic: depth,
                       per topic with                    points, Q&A verdicts,
                       segments                          tips; mismatch in code
  stage 3  notes       model, 1 request    notes.py      key points per topic,
                                                         strengths, improvements

So a report costs at most 2 + (topics with segments) requests when the
transcript fits in one stage 1 request, plus at most one retry each
(model.py). Requests run one at a time, paced process-wide.

Failure isolation: a failed stage 1 leaves the facts that need no model
(timing, timeline, pauses, raised voice) and skips stages 2 and 3, because
they judge the structure stage 1 finds. A failed stage 2 request costs only
its topic ("assessment_unavailable"). A failed stage 3 costs only the key
points and the overall section: the notes' Q&A list is built in code from
the transcript and stage 2's verdicts, with no request of its own.
report["errors"] names each failure.

The report (version 2, docs/contracts.md section 5) has three sections:
measured (computed in code from the transcript and stage 1's labels),
ai_assessment (model opinions) and notes (the model's key points, and the
Q&A list from our transcript). Every object the model wrote carries
"ai_generated": true; the Q&A list's entries carry false.
"""

import asyncio
import json
import logging
from time import perf_counter

from vaani.config import LectureSettings, Settings
from vaani.lectures import judge, metrics, notes, structure
from vaani.lectures.model import Cancelled, ModelCaller, Pacer, StepFailed
from vaani.lectures.store import LectureStore
from vaani.providers.base import LLMProvider
from vaani.providers.chain import build_chain
from vaani.spend import RequestCap

log = logging.getLogger("vaani.lectures.analyze")

REPORT_VERSION = 2
# Shown with every report: what the transcript, and so the report, can see.
NOTE = "only speech the microphone picked up clearly is analysed"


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


class Analyzer:
    def __init__(
        self, store: LectureStore, cfg: LectureSettings, llm: LLMProvider | None
    ) -> None:
        self._store = store
        self._cfg = cfg
        self._llm = llm  # None: [llm].enabled is false; model stages then fail
        # One pacer for the process: two lectures analysed at once still
        # share the provider's requests-a-minute limit.
        self._pacer = Pacer(cfg.analysis_min_interval_s)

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
            "lecture %s: report ready in %.0f ms, %d model requests "
            "(%d section errors, %d dropped)",
            lecture_id,
            (perf_counter() - started) * 1000,
            report["llm_calls"],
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
        caller = ModelCaller(self._llm, self._pacer)  # counts THIS lecture's
        errors: dict[str, str] = {}
        dropped = 0
        carried = await self._carried_items(lecture)

        # Stage 1: structure (model).
        found: structure.Found | None = None
        try:
            found = await structure.run(caller, topics, segments, carried, cfg, cancel)
            dropped += found.dropped
        except StepFailed as exc:
            errors["structure"] = str(exc)

        # Facts (code only). Without stage 1 there are no labels: the
        # timeline has no topics, and the per-topic facts are null.
        line = metrics.timeline(segments, found.labels if found else None, cfg.pause_s)
        measured: dict = {
            "timing": metrics.timing(lecture, segments, cfg),
            "timeline": line,
            "pauses": metrics.pauses(line, cfg.pause_s),
            "topics": None,
            "coverage": None,
            "off_topic_minutes": None,
            "questions": None,
            "open_items": None,
            "raised_voice": metrics.raised_voice(segments, cfg.loud_db_over_median),
            "gaps_not_transcribed": metrics.gaps(chunks, cfg.chunk_seconds),
        }
        report: dict = {
            "version": REPORT_VERSION,
            "note": NOTE,
            "measured": measured,
            "ai_assessment": None,
            "notes": None,
        }
        if found is not None:
            rows, coverage, off_topic = metrics.topic_minutes(
                topics, found.labels, segments, cfg
            )
            measured |= {
                "topics": rows,
                "coverage": coverage,
                "off_topic_minutes": off_topic,
                "questions": found.questions,
                "open_items": metrics.open_items(
                    lecture_id, found.questions, carried, found.addressed, segments
                ),
            }
            # Stage 2: judge each topic (model, one request per topic).
            assessment, lost, failed = await judge.judge_all(
                caller, lecture, rows, found.questions, segments, cfg, cancel
            )
            dropped += lost
            errors |= failed
            # Stage 3: key points and overall (model), from the results above
            # only. The Q&A list is code: it stays even if stage 3 fails.
            try:
                points, overall, lost = await notes.write_notes(
                    caller, lecture, measured, assessment, segments, cancel
                )
                dropped += lost
            except StepFailed as exc:
                errors["notes"] = str(exc)
                points, overall = None, None
            report["ai_assessment"] = assessment | {"overall": overall}
            report["notes"] = {
                "key_points": points,
                "topics_not_found": coverage["not_found"],
                "qa": notes.qa_list(
                    found.questions,
                    assessment["qa_verdicts"],
                    segments,
                    cfg.answer_excerpt_chars,
                ),
            }

        report["llm_calls"] = caller.calls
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
            report = json.loads(row["report_json"])
            # Report v2 keeps them under "measured"; v1 at the top level.
            for item in (report.get("measured") or report).get("open_items") or []:
                key = (item["from_lecture_id"], tuple(item["question_segment_ids"]))
                latest[key] = item
        return [item for item in latest.values() if item["status"] == "open"]
