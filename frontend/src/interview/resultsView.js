/**
 * resultsView.js -- the server's interview report (version 2,
 * docs/contracts.md 7.3) turned into exactly what the results screen and its
 * print view draw. Pure: no React, no config.js, so node tests it
 * (results.test.js) on a fixture built from the contract's example
 * (interviewFixtures.js).
 *
 * The server computes every number and every verdict (scores, the hint cap,
 * correct / partly correct / incorrect). This file never recomputes one: it
 * picks words, formats percentages and times, and builds the links back to
 * the lecture report. The parts:
 *   headline, counts   the overall score; answered / skipped / hints, the rest
 *   strong, weak       concepts at or above, and below, the server's bars
 *   focusNext          what to study next, lowest score first, each with its
 *                      key points and links to the lecture lines that teach it
 *   missing            the key points answered questions missed, by concept
 *   wrong              every wrong statement: the student's words, why, the
 *                      correct version, and where the lecture teaches it
 *   questions          one card each: verdict badge, the answer (and the
 *                      follow-up question and its answer, if one was asked), its key
 *                      points marked, wrong statements, how to improve, and
 *                      the answer outline (collapsed on screen)
 *
 * observePath ("/observe") is passed in by the caller, as config.js cannot
 * load in plain node. A lecture link is <observePath>?id=<lecture>&seg=<line>:
 * it opens that lecture's report with the transcript line marked.
 */

import { formatTimestamp } from '../lecture/timeFormat.js';
import {
  END_LABEL, LEVEL_LABEL, RESULT_LABEL, STATUS_LABEL, TEXT, TYPE_LABEL, VERDICT_LABEL,
} from './interviewContent.js';

export const REPORT_VERSION = 2;

// Observe's chip classes (lectureReport.css): solid = covered / correct,
// dashed = partly, red = missed / incorrect, dotted = not scored or answered.
const CHIP = { covered: 'lc-chip-covered', partly: 'lc-chip-partly_correct', missed: 'lc-chip-not_covered' };
const VERDICT_CHIP = {
  correct: 'lc-chip-correct',
  'partly correct': 'lc-chip-partly_correct',
  incorrect: 'lc-chip-incorrect',
  'not answered': 'lc-chip-not_answered',
};
const NOT_SCORED_CHIP = 'lc-chip-unverified';

const pad2 = (n) => String(n).padStart(2, '0');

/** 62.5 -> "62.5%", 70 -> "70%", null -> "—" (the server's number, one decimal). */
export function formatPct(pct) {
  if (pct === null || pct === undefined) return '—';
  return `${Math.round(pct * 10) / 10}%`;
}

/** The score line of one question: the number and, when it needs one, why. */
export function scoreOf(q) {
  if (!q.counted) return { text: '—', note: q.status === 'answered' ? 'Not scored' : 'Not counted' };
  let note = null;
  if (q.capped_by_hint) note = `Capped at ${formatPct(q.score_pct)}: a hint was used`;
  else if (q.hint_used) note = 'Hint used';
  return { text: formatPct(q.score_pct), note };
}

/** A question's verdict badge; null (not scored) reads "Not scored". */
export function verdictOf(verdict) {
  if (!verdict) return { label: 'Not scored', chip: NOT_SCORED_CHIP };
  return { label: VERDICT_LABEL[verdict] ?? verdict, chip: VERDICT_CHIP[verdict] ?? NOT_SCORED_CHIP };
}

export function makeLink(observePath) {
  return (lectureId, segmentId) => `${observePath}?id=${encodeURIComponent(lectureId)}&seg=${segmentId}`;
}

/** Links to lecture lines, labelled with their time ("at 02:15"). */
function lineLinks(lectureId, lines, link) {
  return lines.map((l) => ({
    key: `${lectureId}-${l.segment_id}`,
    label: `at ${formatTimestamp(l.start_ms)}`,
    href: link(lectureId, l.segment_id),
  }));
}

/** A wrong statement's cites ({ lecture_id, segment_id, start_ms }) as links. */
function citeLinks(cites, link) {
  return cites.map((c) => ({
    key: `${c.lecture_id}-${c.segment_id}`,
    label: `at ${formatTimestamp(c.start_ms)}`,
    href: link(c.lecture_id, c.segment_id),
  }));
}

const wrongOf = (w, i, link) => ({
  key: i, quote: w.quote, why: w.why, correct: w.correct, links: citeLinks(w.cites ?? [], link),
});

function keyPointOf(kp, i, link) {
  const scored = kp.result !== null && kp.result !== undefined;
  return {
    key: i,
    text: kp.text,
    result: kp.result ?? null,
    label: scored ? RESULT_LABEL[kp.result] ?? kp.result : 'Not scored',
    chip: scored ? CHIP[kp.result] ?? NOT_SCORED_CHIP : NOT_SCORED_CHIP,
    quotes: kp.quotes ?? [],
    links: (kp.cites ?? []).filter((c) => c.segment_ids?.length).map((c) => ({
      key: `${c.lecture_id}-${c.segment_ids[0]}`,
      label: TEXT.results.taughtAt,
      href: link(c.lecture_id, c.segment_ids[0]),
    })),
  };
}

/** "2 covered · 1 missed": the key points marked, in one line. */
export function marksOf(keyPoints) {
  const n = (r) => keyPoints.filter((k) => k.result === r).length;
  return ['covered', 'partly', 'missed']
    .filter((r) => n(r) > 0)
    .map((r) => `${n(r)} ${RESULT_LABEL[r].toLowerCase()}`)
    .join(' · ');
}

function questionOf(q, link, multi) {
  const keyPoints = (q.key_points ?? []).map((kp, i) => keyPointOf(kp, i, link));
  return {
    key: q.index,
    no: pad2(q.index + 1),
    text: q.text,
    tags: [TYPE_LABEL[q.type] ?? q.type, LEVEL_LABEL[q.difficulty] ?? q.difficulty],
    sources: q.sources.map((s) => (multi ? `${s.title} · ${s.concept}` : `${s.topic} · ${s.concept}`)),
    statusLabel: STATUS_LABEL[q.status] ?? q.status,
    answer: q.answer || null,
    // The one follow-up asked on this question, and the answer to it (null:
    // none asked; a report built before follow-ups has neither key).
    followUp: q.follow_up || null,
    followUpAnswer: q.follow_up_answer || null,
    verdict: verdictOf(q.verdict),
    score: scoreOf(q),
    marks: marksOf(keyPoints),
    keyPoints,
    wrong: (q.wrong ?? []).map((w, i) => wrongOf(w, i, link)),
    improve: q.improve ?? [],
  };
}

// The key starts with the row's place: two rows may name the same concept.
const where = (c, multi) => (multi ? `${c.title} · ${c.topic}` : c.topic);
const conceptRow = (c, i, multi) => ({ key: `${i}-${c.lecture_id}-${c.concept}`, concept: c.concept, where: where(c, multi), score: formatPct(c.score_pct) });

export function buildResultsView(report, { observePath }) {
  if (!report || report.version !== REPORT_VERSION) return { outdated: true };
  const link = makeLink(observePath);
  const s = report.summary;
  const multi = report.mode === 'multi';
  const rest = [[s.not_answered, 'not answered'], [s.not_asked, 'not asked'], [s.unscored, 'not scored']]
    .filter(([n]) => n > 0).map(([n, words]) => `${n} ${words}`);
  return {
    outdated: false,
    multi,
    lectures: report.lectures.map((l) => l.title),
    endedBy: END_LABEL[report.end_reason] ?? report.end_reason,
    headline: s.overall_pct === null
      ? { lead: TEXT.results.noScore, accent: TEXT.results.nothing }
      : { lead: formatPct(s.overall_pct), accent: TEXT.results.scored },
    counts: {
      answered: `${s.answered} / ${s.total}`,
      skipped: String(s.skipped),
      hints: String(s.hints_used),
      rest: rest.join(' · '),
      counted: `${s.counted} of ${s.total} questions count towards the score`,
    },
    perLecture: multi
      ? s.per_lecture.map((l) => ({
        key: l.lecture_id, title: l.title, score: formatPct(l.score_pct),
        questions: `${l.questions} ${l.questions === 1 ? 'question' : 'questions'}`,
        width: l.score_pct === null ? 0 : Math.max(0, Math.min(100, l.score_pct)),
      }))
      : [],
    strong: s.strong.map((c, i) => conceptRow(c, i, multi)),
    weak: s.weak.map((c, i) => conceptRow(c, i, multi)),
    focusNext: s.focus_next.map((c, i) => ({
      ...conceptRow(c, i, multi),
      keyPoints: c.key_points ?? [],
      links: lineLinks(c.lecture_id, c.lines ?? [], link),
    })),
    missing: s.missing.map((c, i) => ({ ...conceptRow(c, i, multi), keyPoints: c.key_points ?? [] })),
    wrong: s.wrong.map((w, i) => ({ ...wrongOf(w, i, link), question: `Q${pad2(w.question + 1)}` })),
    questions: report.questions.map((q) => questionOf(q, link, multi)),
    // How the server corrected the model, e.g. "1 × quote not found -> missed".
    corrections: Object.entries(report.scoring?.corrections ?? {}).map(([why, n]) => `${n} × ${why}`),
    notice: report.plan?.notice ?? null,
  };
}
