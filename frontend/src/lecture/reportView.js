/**
 * reportView.js -- turn the server's report v3 (docs/contracts.md section 5,
 * LECTURE API v0.4) and the transcript into exactly what the report page
 * and its print view draw.
 *
 * Pure: no React, so a node script tests it (lectureReport.test.js). The
 * server computes every number and decides every rule (for example whether
 * a topic needed more time); this file only picks words, works out bar
 * widths, and keeps each rule's display honest.
 *
 * The parts, as the report has them:
 *   measured          code's numbers: late start, length, minutes per topic
 *                     (bars of actual time), pauses
 *   summary           the class summary: per topic its concepts as a
 *                     checklist, discovered topics, topics not found, and the
 *                     Q&A with the teacher's real answer
 *   study             the study notes per topic, as taught, with its interview
 *                     questions (questionView.js), and "Not taught in this
 *                     lecture" (feat/notes-history)
 *   feedback          for the educator: topics that needed more time and
 *                     the concepts missing, answers to improve, deferred
 *                     questions, tips, strengths, top improvements
 * summary, study and feedback are AI-written: the page labels them so.
 *
 * Every item that can be clicked carries `target`: the id of the transcript
 * segment to scroll to and highlight (or null when there is none).
 */

import { errorParts } from './reportErrors.js';
import { completionOf } from './completion.js';
import { questionsOf } from './questionView.js';
import { formatMinutes, formatSeconds, formatTimestamp } from './timeFormat.js';

export const REPORT_VERSION = 3;

// Stage 1's words: what the recording shows, never a verdict on the teacher.
export const OUTCOME_LABEL = {
  answer_found: 'Answer found',
  deferred: 'Deferred',
  no_answer_found: 'No answer found',
};
// A concept's status. "unverified": the model said covered but cited no
// transcript line that backs it, so the claim was not kept.
export const CONCEPT_LABEL = {
  covered: 'Covered',
  not_covered: 'Not covered',
  planned_for_later: 'Planned for later',
  unverified: 'Unverified',
};
export const VERDICT_LABEL = {
  correct: 'Correct',
  partly_correct: 'Partly correct',
  incorrect: 'Incorrect',
  deferred: 'Deferred',
  not_answered: 'Not answered',
};
export const OFF_SCHEDULE = 'Recorded on a different day or time than planned';

/** A concept's chip: its words and its CSS class (lc-chip-<status>). */
export function conceptChip(status) {
  return { label: CONCEPT_LABEL[status] ?? status, className: `lc-chip-${status}` };
}

/** The needs-more-time display rule. The server sets needs_more_time only
 *  when a concept is not_covered; the page then says "needed more time" and
 *  names exactly those concepts. Otherwise it says nothing about time: null.
 *  Concepts planned for later or unverified never count. */
export function moreTimeOf(topic) {
  if (!topic.needs_more_time) return null;
  const missing = topic.concepts.filter((c) => c.status === 'not_covered').map((c) => c.concept);
  return missing.length ? missing : null;
}

/** The first segment that ends at or after `ms`: where a silence or a time
 *  without segment ids points to. null when the transcript is empty or
 *  already over. */
export function segmentAt(segments, ms) {
  const hit = segments.find((s) => s.end_ms >= ms);
  return hit ? hit.id : null;
}

const no = (t) => (t.discovered ? '+' : String(t.idx + 1).padStart(2, '0'));
const first = (ids) => (ids && ids.length ? ids[0] : null);

/** Punctuality from late_minutes (negative: started early):
 *   "unknown"  the recording's wall-clock start is not known;
 *   "off"      it started more than maxOffMin before or after the scheduled
 *              start: another day or another slot, so "Late by 300 min"
 *              would be nonsense;
 *   "on" / "late". */
function punctualityOf(late, maxOffMin) {
  if (late === null || late === undefined) return 'unknown';
  if (Math.abs(late) > maxOffMin) return 'off';
  return Math.round(late) <= 0 ? 'on' : 'late';
}

/** The big verdict line, in two parts: `lead` in ink, `accent` in red.
 *  `long`: the page sets it smaller. Without a known start: the tape's length. */
function verdictOf(timing, punctuality) {
  const n = Math.round(timing.late_minutes);
  if (punctuality === 'on') return { lead: 'On', accent: 'time.', long: false };
  if (punctuality === 'late') return { lead: 'Late by', accent: `${formatMinutes(n)}.`, long: n > 90 };
  if (punctuality === 'off') return { lead: 'Recorded on a different day or time than', accent: 'planned.', long: true };
  return { lead: 'Taped', accent: `${formatMinutes(timing.actual_minutes)}.`, long: true };
}

/** The one silence rule: every gap of min_s or more, each "12:40 to 13:05
 *  (25 s)", the count and the total. A report from before LECTURE API v0.5
 *  has no list and a total in minutes. `after(ms)`: the segment to jump to. */
function pausesOf(p, after) {
  const totalS = p.total_s ?? Math.round((p.total_minutes ?? 0) * 60);
  return {
    count: p.count,
    total: formatSeconds(totalS),
    minS: p.min_s,
    items: (p.items ?? []).map((x) => ({
      label: `${formatTimestamp(x.start_ms)} to ${formatTimestamp(x.end_ms)} (${formatSeconds(x.duration_s)})`,
      target: after(x.end_ms),
    })),
  };
}

function measuredOf(m, maxOffMin, segmentsAfter) {
  const timing = m.timing;
  const kind = punctualityOf(timing.late_minutes, maxOffMin);
  const words = { unknown: 'Start time not known', off: OFF_SCHEDULE, on: 'On time', late: `Late by ${formatMinutes(Math.round(timing.late_minutes))}` };
  const rows = m.topics ?? [];
  // One shared scale, so a 10-minute bar is twice a 5-minute bar.
  const scale = Math.max(0.1, ...rows.map((t) => t.actual_minutes));
  return {
    punctuality: words[kind],
    verdict: verdictOf(timing, kind),
    // Whole minutes, as text: "52 min", or "2 h 10 min" over 90.
    actual: formatMinutes(Math.round(timing.actual_minutes)),
    scheduled: formatMinutes(Math.round(timing.scheduled_minutes)),
    taught: m.topics ? rows.filter((t) => t.segment_ids.length).length : null,
    planned: m.topics ? rows.filter((t) => !t.discovered).length : null,
    pauses: pausesOf(m.pauses, segmentsAfter),
    topics: m.topics === null ? null : rows.map((t) => ({
      idx: t.idx,
      no: no(t),
      name: t.name,
      discovered: t.discovered,
      minutes: formatMinutes(t.actual_minutes),
      share: `${Math.round(t.share_of_session_pct)}%`,
      pct: (t.actual_minutes / scale) * 100,
      target: first(t.segment_ids),
    })),
    offTopic: m.off_topic_minutes == null ? null : formatMinutes(m.off_topic_minutes),
    delivery: deliveryOf(m),
  };
}

/** "Delivery (measured)": the sentences the server wrote from the audio
 *  (lectures/delivery.py), shown as they are, so the page, summary.md and
 *  the PDF say the same words. undefined: a report from before the section
 *  existed, not shown. { lines: null }: the recording was transcribed
 *  before the numbers were taken, so the page says "not measured". */
function deliveryOf(m) {
  if (!('delivery' in m)) return undefined;
  return { lines: m.delivery ? m.delivery.lines : null };
}

function qaOf(q) {
  return {
    time: formatTimestamp(q.at_ms),
    question: q.question,
    answer: q.answer, // the transcript's words; null when no answer was found
    outcome: q.outcome,
    outcomeLabel: OUTCOME_LABEL[q.outcome] ?? q.outcome,
    verdict: q.verdict,
    verdictLabel: q.verdict ? VERDICT_LABEL[q.verdict] : 'Not judged',
    target: first(q.question_segment_ids),
    answerTarget: first(q.answer_segment_ids),
  };
}

function summaryOf(s, measuredTopics) {
  const rowOf = new Map((measuredTopics ?? []).map((t) => [t.idx, t]));
  return {
    topics: s.topics.map((t) => ({
      idx: t.idx,
      no: no(t),
      name: t.name,
      discovered: t.discovered,
      scope: t.scope_note || null,
      minutes: formatMinutes(t.actual_minutes),
      concepts: t.concepts.map((c) => ({
        text: c.concept,
        status: c.status,
        ...conceptChip(c.status),
        target: first(c.segment_ids),
      })),
      moreTime: moreTimeOf(t),
      target: rowOf.get(t.idx)?.target ?? null,
    })),
    notFound: s.topics_not_found,
    unavailable: s.assessment_unavailable,
    qa: s.qa.map(qaOf),
  };
}

/** The study notes, per topic, and what was not taught. null for a report
 *  from before LECTURE API v0.5, or when stage 1 failed. */
function studyOf(n) {
  return {
    topics: n.detailed.map((t) => ({
      key: t.topic_idx,
      topic: t.topic,
      discovered: t.discovered,
      sections: t.sections.map((s) => ({ heading: s.heading, points: s.points, target: first(s.segment_ids) })),
      // Interview questions (LECTURE API v0.8): empty lists for older reports.
      questions: questionsOf(t.topic_idx, t.questions),
      // The teacher's answer (v0.9): true / false, null before it.
      completed: t.completed ?? null,
      // A completed topic's "not taught but important for interviews".
      important: (t.important_for_interviews ?? []).map((i) => ({ concept: i.concept, summary: i.summary })),
    })),
    unavailable: n.unavailable,
    notCovered: n.not_taught.not_covered.map((c) => ({ topic: c.topic, concept: c.concept, whatItIs: c.what_it_is })),
    later: n.not_taught.planned_for_later.map((c) => ({ topic: c.topic, concept: c.concept })),
  };
}

function feedbackOf(f, measuredTopics) {
  const target = new Map((measuredTopics ?? []).map((t) => [t.idx, t.target]));
  return {
    moreTime: f.needs_more_time.map((t) => ({ name: t.name, missing: t.not_covered, target: target.get(t.idx) ?? null })),
    toImprove: f.answers_to_improve.map((a) => ({
      ...qaOf({ ...a, outcome: null }),
      explanation: a.explanation,
      include: a.complete_answer_should_include,
    })),
    deferred: f.deferred_questions.map((q) => qaOf({ ...q, outcome: 'deferred', verdict: null })),
    tips: f.improvement_tips.map((t) => ({ topic: t.topic, tip: t.tip, target: target.get(t.topic_idx) ?? null })),
    strengths: f.overall ? f.overall.strengths : null,
    improvements: f.overall ? f.overall.top_improvements : null,
  };
}

/** The bar the topics were judged against: typed by the owner, or inferred
 *  by the AI from the plan when the field was left empty (null text: the
 *  inference failed, or stage 1 did, so nothing was judged). */
export function expectationsOf(e) {
  // missing: no bar was set (the inferring request failed); the print views
  // then say "not available" instead of printing the fallback sentence.
  if (e.source === 'user') return { label: 'Expectations', text: e.text, inferred: false, missing: false };
  return {
    label: 'Expectations (AI-inferred)',
    text: e.text ?? 'Unavailable: the topics were judged without a shared bar.',
    inferred: true,
    missing: !e.text,
  };
}

function notesFor(report) {
  const notes = [];
  const gaps = report.measured.gaps_not_transcribed ?? [];
  if (gaps.length) {
    const where = gaps.map((g) => `${formatTimestamp(g.start_ms)}-${formatTimestamp(g.end_ms)}`).join(', ');
    notes.push(`${gaps.length} part(s) of the recording could not be transcribed (${where}). The report cannot see what was said there.`);
  }
  if (report.dropped_findings > 0) {
    notes.push(`${report.dropped_findings} AI finding(s) were dropped because they did not point to real transcript lines.`);
  }
  if (report.unverified_concepts > 0) {
    notes.push(`${report.unverified_concepts} concept(s) the AI called covered cite no transcript line: shown as unverified.`);
  }
  return notes;
}

/** report: the report JSON. segments (optional): the transcript, so a
 *  pause can jump to the line after it; without it a pause is plain text.
 *  lectureId: this lecture (an open item from
 *  another lecture is "carried"). maxOffMin: config.js LECTURE_MAX_SPAN_MIN,
 *  passed in so node can test it. No transcript is needed: report v3 carries
 *  its quotes, copied from the transcript by the server. A report of an
 *  older version: { outdated: true }. */
export function buildReportView(report, lectureId, { maxOffMin }, segments = []) {
  if (report.version !== REPORT_VERSION) return { outdated: true };
  const measured = measuredOf(report.measured, maxOffMin, (ms) => segmentAt(segments, ms));
  const carried = (report.measured.open_items ?? []).filter((o) => o.from_lecture_id !== lectureId);
  return {
    outdated: false,
    note: report.note ?? null, // shown with every report (contracts.md section 5)
    expectations: expectationsOf(report.expectations),
    measured,
    summary: report.class_summary ? summaryOf(report.class_summary, measured.topics) : null,
    study: report.notes ? { ...studyOf(report.notes), completion: completionOf(report.completion) } : null,
    feedback: report.educator_feedback ? feedbackOf(report.educator_feedback, measured.topics) : null,
    // Deferred questions of earlier lectures of this class, closed when this
    // one answered them. This lecture's own are in feedback.deferred.
    carried: carried.map((o) => ({ text: o.text, status: o.status })),
    notes: notesFor(report),
    // [{ key, part, detail }]: the page names each failed part, with the
    // server's text behind "Details" (reportErrors.js).
    sectionErrors: errorParts(report.errors, report.measured.topics),
  };
}
