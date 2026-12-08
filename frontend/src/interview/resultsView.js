/**
 * resultsView.js -- turn the server's interview report (version 1,
 * docs/contracts.md 7.3) into exactly what the results screen and its print
 * view draw. Pure: no React, no config.js, so node tests it (results.test.js)
 * on a fixture built from the contract's example (interviewFixtures.js).
 *
 * The server computes every number (scores, the hint cap, per-lecture means,
 * strongest / weakest / revise next). This file never recomputes one: it
 * picks words, formats percentages, and builds the links back to the
 * lecture report. The parts:
 *   headline    the overall score, or "No score." when nothing counted
 *   counts      answered / skipped / hints, and the rest in one line
 *   perLecture  multi mode only: each lecture's questions and score
 *   strongest, weakest, revise   concept rows (revise ones link to the lines)
 *   questions   per question: text, answer, follow-up, score with its
 *               hint-cap or not-scored note, key points with their result
 *               and links to where each was taught
 *
 * observePath ("/observe", config.js OBSERVE_PATH) is passed in by the
 * caller, as config.js cannot load in plain node. A lecture link is
 * <observePath>?id=<lecture>&seg=<segment id>: it opens that lecture's report
 * with the transcript line marked (ReportScreen.jsx, transcriptPref.js).
 */

import {
  END_LABEL, LEVEL_LABEL, RESULT_LABEL, STATUS_LABEL, TEXT, TYPE_LABEL,
} from './interviewContent.js';

export const REPORT_VERSION = 1;

// A key point's chip, reusing Observe's chip classes (lectureReport.css):
// solid ink = covered, dashed = partly, red = missed, dotted = not scored.
const CHIP = { covered: 'lc-chip-covered', partly: 'lc-chip-partly_correct', missed: 'lc-chip-not_covered' };
const NOT_SCORED_CHIP = 'lc-chip-unverified';

const pad2 = (n) => String(n).padStart(2, '0');

/** 62.5 -> "62.5%", 70 -> "70%", null -> "—" (the server's number, one decimal). */
export function formatPct(pct) {
  if (pct === null || pct === undefined) return '—';
  return `${Math.round(pct * 10) / 10}%`;
}

/** The score line of one question: the number and, when it needs one, why. */
export function scoreOf(q) {
  if (!q.counted) {
    // answered but unusable to the scorer, or not_answered / not_asked
    const note = q.status === 'answered' ? 'Not scored' : 'Not counted';
    return { text: '—', note };
  }
  let note = null;
  if (q.capped_by_hint) note = `Capped at ${formatPct(q.score_pct)}: a hint was used`;
  else if (q.hint_used) note = 'Hint used';
  return { text: formatPct(q.score_pct), note };
}

function linksOf(cites, lectureLink, multi) {
  return cites
    .filter((c) => c.segment_ids && c.segment_ids.length > 0)
    .map((c) => ({
      key: `${c.lecture_id}-${c.segment_ids[0]}`,
      label: multi ? `${TEXT.results.taughtAt}: ${c.title}` : TEXT.results.taughtAt,
      href: lectureLink(c.lecture_id, c.segment_ids[0]),
    }));
}

function keyPointOf(kp, i, lectureLink, multi) {
  const scored = kp.result !== null && kp.result !== undefined;
  return {
    key: i,
    text: kp.text,
    result: kp.result ?? null,
    label: scored ? RESULT_LABEL[kp.result] ?? kp.result : 'Not scored',
    chip: scored ? CHIP[kp.result] ?? NOT_SCORED_CHIP : NOT_SCORED_CHIP,
    quotes: kp.quotes ?? [],
    links: linksOf(kp.cites ?? [], lectureLink, multi),
  };
}

function questionOf(q, lectureLink, multi) {
  return {
    key: q.index,
    no: pad2(q.index + 1),
    text: q.text,
    tags: [TYPE_LABEL[q.type] ?? q.type, LEVEL_LABEL[q.difficulty] ?? q.difficulty],
    sources: q.sources.map((s) => (multi ? `${s.title} · ${s.concept}` : `${s.topic} · ${s.concept}`)),
    status: q.status,
    statusLabel: STATUS_LABEL[q.status] ?? q.status,
    answer: q.answer || null,
    followUp: q.follow_up && q.follow_up.question ? q.follow_up : null,
    hintUsed: Boolean(q.hint_used),
    score: scoreOf(q),
    keyPoints: (q.key_points ?? []).map((kp, i) => keyPointOf(kp, i, lectureLink, multi)),
  };
}

// The key starts with the row's place: two rows may name the same concept
// in the same lecture (two topics), and React keys must differ.
const conceptRow = (c, i) => ({ key: `${i}-${c.title}-${c.concept}`, concept: c.concept, where: `${c.title} · ${c.topic}`, score: formatPct(c.score_pct) });

export function buildResultsView(report, { observePath }) {
  if (!report || report.version !== REPORT_VERSION) return { outdated: true };
  const lectureLink = (lectureId, segmentId) => `${observePath}?id=${encodeURIComponent(lectureId)}&seg=${segmentId}`;
  const s = report.summary;
  const multi = report.mode === 'multi';
  // Everything not answered or skipped, in one quiet line, only what is there.
  const rest = [
    [s.dont_know, 'did not know'],
    [s.not_answered, 'not answered'],
    [s.not_asked, 'not asked'],
    [s.unscored, 'not scored'],
  ].filter(([n]) => n > 0).map(([n, words]) => `${n} ${words}`);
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
        key: l.lecture_id,
        title: l.title,
        questions: `${l.questions} ${l.questions === 1 ? 'question' : 'questions'}`,
        score: formatPct(l.score_pct),
        width: l.score_pct === null ? 0 : Math.max(0, Math.min(100, l.score_pct)),
      }))
      : [],
    strongest: s.strongest.map(conceptRow),
    weakest: s.weakest.map(conceptRow),
    revise: s.revise_next.map((c, i) => ({
      ...conceptRow(c, i),
      href: c.segment_ids && c.segment_ids.length > 0 ? lectureLink(c.lecture_id, c.segment_ids[0]) : null,
    })),
    questions: report.questions.map((q) => questionOf(q, lectureLink, multi)),
    // How the server corrected the model, e.g. "1 quote not found -> missed".
    corrections: Object.entries(report.scoring?.corrections ?? {}).map(([why, n]) => `${n} × ${why}`),
    notice: report.plan?.notice ?? null,
  };
}
