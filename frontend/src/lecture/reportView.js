/**
 * reportView.js -- turn the server's report JSON (docs/contracts.md section 5)
 * and the transcript into exactly what ReportView.jsx draws.
 *
 * Pure: no React, so a node script tests it (reportView.test.js). The server
 * computes every number; this file only picks words and works out bar widths.
 *
 * Every item that can be clicked carries `target`: the id of the transcript
 * segment to scroll to and highlight (or null when there is none).
 *
 * A section the server could not build is null in the report: the view
 * leaves it out and `sectionErrors` says why, so the page can show that.
 */

import { formatMinutes, formatTimestamp } from './timeFormat.js';

export const OUTCOME_LABEL = {
  answer_found: 'Answer found',
  deferred: 'Deferred',
  no_answer_found: 'No answer found',
};
// LECTURE API v0.2 words: they say what the recording shows, never a verdict
// on the teacher (a topic taught where the microphone heard nothing clearly
// is "not found in the recording").
export const STATUS_LABEL = {
  found: 'Found',
  partly_found: 'Partly found',
  not_found_in_recording: 'Not found in the recording',
};

/** The first segment that ends at or after `ms`: where a silence or a time
 *  without segment ids points to. null when the transcript is empty or
 *  already over. */
export function segmentAt(segments, ms) {
  const hit = segments.find((s) => s.end_ms >= ms);
  return hit ? hit.id : null;
}

function textOf(segments, ids) {
  const byId = new Map(segments.map((s) => [s.id, s.text]));
  return ids.map((id) => byId.get(id)).filter(Boolean).join(' ');
}

export const OFF_SCHEDULE = 'Recorded on a different day or time than planned';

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
 *  Punctuality when the recording's wall-clock start is known (a browser
 *  recording sends it; an upload sends it if the start time was given), else
 *  coverage, else the length of the tape. `long`: the page sets it smaller. */
function verdictOf(timing, coverage, punctuality) {
  const n = Math.round(timing.late_minutes);
  if (punctuality === 'on') return { lead: 'On', accent: 'time.', long: false };
  // Over 90 min the red part is "2 h 59 min.", which never wraps
  // (lectureReport.css): too wide for the big size, so the smaller one.
  if (punctuality === 'late') return { lead: 'Late by', accent: `${formatMinutes(n)}.`, long: n > 90 };
  // Only "planned." in red: the red part never breaks (lectureReport.css),
  // and "than planned." as one piece is wider than a phone.
  if (punctuality === 'off') return { lead: 'Recorded on a different day or time than', accent: 'planned.', long: true };
  if (coverage) return { lead: `${coverage.found} / ${coverage.total} topics`, accent: 'found.', long: true };
  return { lead: 'Taped', accent: `${formatMinutes(timing.actual_minutes)}.`, long: true };
}

function headline(timing, coverage, maxOffMin) {
  const kind = punctualityOf(timing.late_minutes, maxOffMin);
  const words = {
    unknown: null,
    off: OFF_SCHEDULE,
    on: 'On time',
    late: `Late by ${formatMinutes(Math.round(timing.late_minutes))}`,
  };
  return {
    punctuality: words[kind], // null: the recording's wall-clock start is unknown
    verdict: verdictOf(timing, coverage, kind),
    length: `${formatMinutes(timing.actual_minutes)} of ${formatMinutes(timing.scheduled_minutes)} scheduled`,
    coverage: coverage ? `${coverage.found} / ${coverage.total} topics found` : null,
  };
}

/** The three boxes next to the verdict: length, coverage, questions. */
function statsOf(report) {
  const qs = report.questions;
  return {
    // Whole minutes, as text: "52 min", or "2 h 10 min" over 90.
    actual: formatMinutes(Math.round(report.timing.actual_minutes)),
    scheduled: formatMinutes(Math.round(report.timing.scheduled_minutes)),
    found: report.coverage ? report.coverage.found : null,
    total: report.coverage ? report.coverage.total : null,
    questions: qs ? qs.length : null,
    deferred: qs ? qs.filter((q) => q.outcome === 'deferred').length : null,
  };
}

function topicRows(topics) {
  // One shared scale, so a 10-minute bar is twice a 5-minute bar.
  const scale = Math.max(1, ...topics.flatMap((t) => [t.planned_minutes, t.actual_minutes]));
  return topics.map((t) => ({
    idx: t.idx,
    no: String(t.idx + 1).padStart(2, '0'), // idx is 0-based; the plan shows 01, 02, ...
    name: t.name,
    status: t.status,
    statusLabel: STATUS_LABEL[t.status] ?? t.status,
    planned: formatMinutes(t.planned_minutes),
    actual: formatMinutes(t.actual_minutes),
    plannedPct: (t.planned_minutes / scale) * 100,
    actualPct: (t.actual_minutes / scale) * 100,
    target: t.segment_ids.length ? t.segment_ids[0] : null,
  }));
}

function notesFor(report) {
  const notes = [];
  const gaps = report.gaps_not_transcribed ?? [];
  if (gaps.length) {
    const where = gaps.map((g) => `${formatTimestamp(g.start_ms)}-${formatTimestamp(g.end_ms)}`).join(', ');
    notes.push(`${gaps.length} part(s) of the recording could not be transcribed (${where}). The report cannot see what was said there.`);
  }
  if (report.dropped_findings > 0) {
    notes.push(`${report.dropped_findings} finding(s) were dropped because they did not point to real transcript lines.`);
  }
  return notes;
}

/** report: the report JSON. segments: the transcript. lectureId: this lecture
 *  (an open item from another lecture is "carried"). maxOffMin: config.js
 *  LECTURE_MAX_SPAN_MIN, passed in so node can test it. Returns the view. */
export function buildReportView(report, segments, lectureId, { maxOffMin }) {
  const topics = report.topics ? topicRows(report.topics) : null;
  return {
    headline: headline(report.timing, report.coverage, maxOffMin),
    stats: statsOf(report),
    topics,
    notFound: report.coverage ? report.coverage.not_found : null,
    // Shown with every report (contracts.md section 5).
    note: report.note ?? null,
    offTopic: report.off_topic_minutes == null ? null : formatMinutes(report.off_topic_minutes),
    questions: report.questions == null ? null : report.questions.map((q) => ({
      outcome: q.outcome,
      outcomeLabel: OUTCOME_LABEL[q.outcome] ?? q.outcome,
      // The server cannot tell speakers apart: always shown as a guess.
      askedBy: `${q.asked_by} (guess)`,
      time: formatTimestamp(q.at_ms),
      text: textOf(segments, q.question_segment_ids),
      target: q.question_segment_ids[0] ?? segmentAt(segments, q.at_ms),
    })),
    openItems: report.open_items == null ? null : report.open_items.map((o) => {
      const carried = Boolean(o.from_lecture_id) && o.from_lecture_id !== lectureId;
      const id = o.question_segment_ids[0] ?? null;
      const seg = segments.find((s) => s.id === id);
      let from = 'Carried from an earlier observation';
      if (!carried) from = seg ? `Deferred in this observation, ${formatTimestamp(seg.start_ms)}` : 'Deferred in this observation';
      // A carried item's segment is in the earlier lecture's transcript, not
      // this one: no target, so it is drawn as a plain row, not a dead button.
      const target = !carried && seg ? id : null;
      return { text: o.text, status: o.status, carried, from, target };
    }),
    silences: (report.timing.dead_time ?? []).map((d) => ({
      label: `${formatTimestamp(d.start_ms)} to ${formatTimestamp(d.end_ms)}`,
      minutes: formatMinutes((d.end_ms - d.start_ms) / 60000),
      target: segmentAt(segments, d.end_ms),
    })),
    // Loudness only. Never called an emotion.
    raisedVoice: (report.raised_voice ?? []).map((r) => ({
      time: formatTimestamp(r.at_ms),
      db: Math.round(r.db_over_median),
      target: r.segment_id,
    })),
    notes: notesFor(report),
    sectionErrors: Object.entries(report.errors ?? {}).map(([k, v]) => `${k}: ${v}`),
  };
}
