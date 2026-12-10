"""Vaani Observe analysis: the transcript and the plan in, the report out.

Runs once per lecture, after `finish` and after every chunk is done or
failed (transcribe.py starts it). Three model stages around code stages
(LLD section 7, learning docs 30 and 31):

  stage 1  structure   model, 1 request    structure.py  topic per segment,
                       (or one per window)               Q&A pairs, topics
                                                         taught not in plan
  facts                code only           metrics.py    minutes and share
                                                         per topic, off-topic,
                                                         timeline, late
                                                         start; pauses in
                                                         speech.py, from VAD
  expectations         model, 0 or 1       expectations  the one bar every
                       request                           topic is judged by:
                                                         typed, or inferred
                                                         from the plan when
                                                         the field was empty
  stage 2  judge       model, 1 request    judge.py      per topic: concepts
                       per topic with                    and their status,
                       segments                          Q&A verdicts, tips;
                                                         needs_more_time in code
  study notes          model, 1 request    study_notes   per topic: notes of
                       per topic with      .py           what was taught, from
                       segments                          its own lines only,
                                                         and interview
                                                         questions in the same
                                                         reply (questions.py);
                                                         "not taught" in code
  stage 3  notes       model, 1 request    notes.py      strengths, top
                                                         improvements
  sections             code only           sections.py   class summary and
                                                         educator feedback

Topic completion (completion.py, schema v9): the analysis starts only once
the teacher's "which topics did you complete?" answer is in, or skipped, or
timed out. Each topic's flag goes to stage 2 (judge.py: nothing "for later"
on a completed topic) and to its study-notes request (how far the notes and
questions go); it costs no request. A lecture finished before v9 has none.

So a report costs at most 3 + 2 x (topics with segments) requests (one
less when the owner typed expectations) when the transcript fits in one
stage 1 request, plus at most one retry each
(model.py). Requests run one at a time, paced process-wide.

Failure isolation: a failed stage 1 leaves the facts that need no model
(timing, timeline, pauses, raised voice) and skips everything else, because
it all judges the structure stage 1 finds. A failed stage 2 request costs
only its topic ("assessment_unavailable"). A failed expectations request
costs only the shared bar: the judges are told to infer one each, and the
report says the expectations were unavailable. A failed study-notes request
costs only that topic's notes ("notes.<idx>"). A failed stage 3 costs only
the overall strengths and improvements. report["errors"]
names each failure.

The report (version 3, docs/contracts.md section 5) says which bar was used
(`expectations`: the text, and "user" or "ai_inferred"), then has four sections:
measured (computed in code), class_summary, notes (the study notes and what
was not taught) and educator_feedback (the checked model opinions, arranged
in code). Every object the model wrote
carries "ai_generated": true; the Q&A entries, copied from the transcript,
carry false.
"""

import asyncio
import json
import logging
from dataclasses import replace
from time import perf_counter

from vaani.config import ChainSettings, LectureSettings, Settings
from vaani.lectures import (
    completion,
    delivery,
    expectations,
    judge,
    metrics,
    notes,
    sections,
    speech,
    structure,
    study_notes,
)
from vaani.lectures.model import (
    Cancelled,
    Exhausted,
    ExhaustedRetry,
    ModelCaller,
    Pacer,
    StepFailed,
    wait_or_cancel,
)
from vaani.lectures.store import LectureStore
from vaani.providers.base import LLMProvider
from vaani.providers.chain import ProviderChain, build_chain
from vaani.spend import RequestCap

log = logging.getLogger("vaani.lectures.analyze")

REPORT_VERSION = 3
# Shown with every report: what the transcript, and so the report, can see.
NOTE = "only speech the microphone picked up clearly is analysed"


def build_analysis_llm(settings: Settings, cap: RequestCap) -> LLMProvider:
    """SCRIPTS ONLY (the server uses [chains].observe_analysis, built in
    providers/chains.py): the provider [lecture].analysis_provider names,
    from its [llm.<name>] settings, with [lecture].analysis_timeout_s as its
    timeout and [lecture].analysis_overload_waits_s as its overload waits.

    Built by build_chain on a COPY of the settings whose provider_order is
    that one name: the same key check and spend cap as the conversation.
    """
    name = settings.lecture.analysis_provider
    llm = settings.llm.model_copy(deep=True)
    llm.provider_order = [name]
    getattr(llm, name).timeout_s = settings.lecture.analysis_timeout_s
    chain = build_chain(settings.model_copy(update={"llm": llm}), cap)
    waits = tuple(settings.lecture.analysis_overload_waits_s)
    entry = replace(chain.entries[0], overload_waits_s=waits)
    return ProviderChain([entry])


class Analyzer:
    def __init__(
        self,
        store: LectureStore,
        cfg: LectureSettings,
        llm: LLMProvider | None,
        pacer: Pacer | None = None,
        *,
        chains: ChainSettings,  # failed_retry_s, failed_retries
    ) -> None:
        self._store = store
        self._cfg = cfg
        self._chains = chains
        self._llm = llm  # None: [llm].enabled is false; model stages then fail
        # One pacer for the process: two lectures analysed at once still
        # share the provider's requests-a-minute limit. app.py passes in the
        # one it also gives the mock interview (planning and scoring use the
        # same analysis model); a script that builds an Analyzer alone gets
        # its own, as before.
        self._pacer = pacer or Pacer(cfg.analysis_min_interval_s)

    async def run(self, lecture_id: str, cancel: asyncio.Event) -> None:
        """Analyse one lecture and store its report (status ready), or mark
        it failed. Never raises, except asyncio.CancelledError."""
        started = perf_counter()
        try:
            # Every provider used up or down: the lecture stays 'processing'
            # and the whole analysis runs again later, when ExhaustedRetry
            # says (lectures/model.py). A restart meanwhile re-runs it.
            retry = ExhaustedRetry(
                self._chains.failed_retry_s, self._chains.failed_retries
            )
            while True:
                try:
                    report = await self._report(lecture_id, cancel)
                    break
                except Exhausted as exc:
                    seconds = retry.wait_s(exc)
                    log.warning(
                        "lecture %s: no analysis provider left (%s); "
                        "analysing again in %.0f s",
                        lecture_id,
                        exc,
                        seconds,
                    )
                    await wait_or_cancel(cancel, seconds)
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
        planned = await self._store.topics(lecture_id)
        segments = await self._store.segments(lecture_id)
        chunks = await self._store.chunks(lecture_id)
        cfg = self._cfg
        caller = ModelCaller(self._llm, self._pacer)  # counts THIS lecture's
        errors: dict[str, str] = {}
        dropped = unverified = 0
        carried = await self._carried_items(lecture)

        # Stage 1: structure (model).
        found: structure.Found | None = None
        try:
            found = await structure.run(caller, planned, segments, carried, cfg, cancel)
            dropped += found.dropped
        except StepFailed as exc:
            errors["structure"] = str(exc)

        # Facts (code only). Without stage 1 there are no labels: the
        # timeline has no topics, and the per-topic facts are null. Pauses
        # come from the speech Silero heard in each chunk, not from the
        # gaps between segments (speech.py).
        quiet = speech.pauses(segments, chunks, cfg)
        line = metrics.timeline(segments, found.labels if found else None, quiet)
        measured: dict = {
            "timing": metrics.timing(lecture, segments, cfg),
            "timeline": line,
            "pauses": metrics.pauses(line, cfg.pause_s),
            "topics": None,
            "off_topic_minutes": None,
            "questions": None,
            "open_items": None,
            "raised_voice": metrics.raised_voice(segments, cfg.loud_db_over_median),
            "gaps_not_transcribed": metrics.gaps(chunks, cfg.chunk_seconds),
            # Pace, loudness and pitch (code, from numbers stored at
            # transcription); per-topic pace is added once stage 1 has topics.
            "delivery": delivery.summary(segments, None, cfg),
        }
        report: dict = {
            "version": REPORT_VERSION,
            "note": NOTE,
            # Typed: shown as is. Empty: inferred below, once stage 1 has
            # worked (nothing is judged without it); until then, no text.
            "expectations": (
                {
                    "text": lecture["expectations"],
                    "source": "user",
                    "ai_generated": False,
                }
                if lecture["expectations"].strip()
                else {"text": None, "source": "ai_inferred", "ai_generated": True}
            ),
            "measured": measured,
            "class_summary": None,
            "notes": None,
            "educator_feedback": None,
        }
        if found is not None:
            # The plan's topics, then the ones stage 1 found taught outside it.
            topics = [{**t, "discovered": False} for t in planned] + [
                {
                    "idx": len(planned) + i,
                    "name": name,
                    "scope_note": "",
                    "discovered": True,
                }
                for i, name in enumerate(found.discovered)
            ]
            rows, off_topic = metrics.topic_minutes(topics, found.labels, segments)
            # The teacher's "completed?" per topic (completion.py): None for
            # a lecture from before schema v9, which is analysed as before.
            # `topic_rows` are what the judge and the study notes see; the
            # measured rows stay as they were.
            done = completion.flags(lecture, planned, len(found.discovered))
            topic_rows = [
                {**r, "completed": c} for r, c in zip(rows, done, strict=True)
            ]
            if lecture["completion"] is not None:
                report["completion"] = {
                    "source": lecture["completion"],
                    "topics": [
                        {
                            "idx": t["idx"],
                            "name": t["name"],
                            "discovered": t["discovered"],
                            "completed": c,
                        }
                        for t, c in zip(topics, done, strict=True)
                    ],
                }
            measured |= {
                "topics": rows,
                "off_topic_minutes": off_topic,
                "questions": found.questions,
                "open_items": metrics.open_items(
                    lecture_id, found.questions, carried, found.addressed, segments
                ),
                "delivery": delivery.summary(segments, rows, cfg),
            }
            # The one bar for every judge: typed, or one inference request
            # on the plan alone (expectations.py). `judged` is the lecture as
            # stages 2 and 3 see it: with that bar as its expectations.
            report["expectations"], bar, failure = await expectations.settle(
                caller, lecture, planned, cfg.inferred_expectations_max_chars, cancel
            )
            if failure:
                errors["expectations"] = failure
            judged = {**lecture, "expectations": bar}
            # Stage 2: judge each topic (model, one request per topic).
            inferred = report["expectations"]["source"] == "ai_inferred"
            assessment, lost, marked, failed = await judge.judge_all(
                caller, judged, topic_rows, found.questions, segments, inferred, cancel
            )
            dropped += lost
            unverified += marked
            errors |= failed
            # Study notes (model, one request per topic with segments, only
            # that topic's lines; the interview questions come in the same
            # reply, for the concepts stage 2 listed) and "not taught" (code,
            # from stage 2).
            detailed, missing, lost, failed = await study_notes.write_all(
                caller, judged, topic_rows, segments, assessment, cfg, cancel
            )
            dropped += lost
            errors |= failed
            report["notes"] = {
                "detailed": detailed,
                "not_taught": study_notes.not_taught(assessment),
                "unavailable": missing,
            }
            # Stage 3: overall strengths and improvements (model), from the
            # results above only. Everything else is code: it stays if
            # stage 3 fails.
            try:
                overall = await notes.write_notes(
                    caller, judged, measured, assessment, cancel
                )
            except StepFailed as exc:
                errors["notes"] = str(exc)
                overall = None
            qa = sections.qa_list(
                found.questions,
                assessment["qa_verdicts"],
                segments,
                cfg.answer_excerpt_chars,
            )
            report["class_summary"] = sections.class_summary(
                assessment, metrics.not_found(rows, found.questions), qa
            )
            report["educator_feedback"] = sections.educator_feedback(
                assessment, qa, overall
            )

        report["llm_calls"] = caller.calls
        # The budget without retries: stage 1 (one request, or one per window),
        # expectations (only when inferred), stage 3, and two per topic with
        # segments (stage 2 and the study notes).
        with_lines = sum(1 for t in (measured["topics"] or []) if t["segment_ids"])
        log.info(
            "lecture %s: %d model requests; budget 3 + 2 x %d topics = %d, "
            "plus one retry each, plus windows",
            lecture_id,
            caller.calls,
            with_lines,
            3 + 2 * with_lines,
        )
        report["dropped_findings"] = dropped
        report["unverified_concepts"] = unverified
        report["errors"] = errors
        if dropped or unverified:
            log.warning(
                "lecture %s: evidence check dropped %d, unverified %d",
                lecture_id,
                dropped,
                unverified,
            )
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
            # Reports v2 and v3 keep them under "measured"; v1 at the top.
            for item in (report.get("measured") or report).get("open_items") or []:
                key = (item["from_lecture_id"], tuple(item["question_segment_ids"]))
                latest[key] = item
        return [item for item in latest.values() if item["status"] == "open"]
