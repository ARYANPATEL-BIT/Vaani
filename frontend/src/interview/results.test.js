/* global process */
/**
 * results.test.js -- the results screen's view, built from report version 1
 * (docs/contracts.md 7.3) on the REAL module, with the fixtures in
 * interviewFixtures.js. No server, no browser, no React. Run with:
 *   node frontend/src/interview/results.test.js
 *
 * Covers: percentages, the headline with and without a score, the counts,
 * the multi-lecture breakdown (and none in single mode), strongest /
 * weakest / revise next with links, each question status, the hint cap,
 * covered / partly / missed key points and their chips, links to the
 * lecture report's lines, and an unknown report version.
 */

import { EMPTY_SINGLE_REPORT, MULTI_REPORT } from './interviewFixtures.js';
import { buildResultsView, formatPct, scoreOf } from './resultsView.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const opts = { observePath: '/observe' };
const v = buildResultsView(MULTI_REPORT, opts);

// --- numbers ---
assert('percentages: one decimal, none when whole, a dash for null',
  formatPct(62.5) === '62.5%' && formatPct(70) === '70%' && formatPct(33.333) === '33.3%' && formatPct(null) === '—');
assert('headline: the overall score, "scored."', v.headline.lead === '62.5%' && v.headline.accent === 'scored.');
assert('counts: answered of total, skipped, hints',
  v.counts.answered === '6 / 10' && v.counts.skipped === '1' && v.counts.hints === '2');
assert('counts: the rest in one line, zeros left out',
  v.counts.rest === '1 did not know · 1 not answered · 1 not asked' && !v.counts.rest.includes('not scored'));
assert('counts: how many questions count', v.counts.counted === '8 of 10 questions count towards the score');

// --- multi mode ---
assert('multi: the per-lecture breakdown, with bar widths', v.multi && v.perLecture.length === 2
  && v.perLecture[0].title === "Newton's laws" && v.perLecture[0].score === '70%' && v.perLecture[0].width === 70
  && v.perLecture[1].questions === '4 questions');
assert('strongest and weakest name the lecture and topic',
  v.strongest[0].concept === 'Inertia' && v.strongest[0].where === "Newton's laws · Newton's first law"
  && v.weakest[0].score === '25%');
assert('revise next links to the first line where it was taught',
  v.revise[0].href === '/observe?id=lec-friction&seg=41');
assert('revise next with no lines has no link', v.revise[1].href === null);

// --- questions ---
const [q0, q1, q2, q3, q4, q5, q6, q7] = v.questions;
assert('numbered from 01, with type and difficulty words', q0.no === '01' && q0.tags.join() === 'Scenario,Easy');
assert('multi: sources name the lecture', q1.sources.join(' | ') === "Newton's laws · Net force | Friction · Static friction");
assert('a full answer: 100%, no note', q0.score.text === '100%' && q0.score.note === null && q0.statusLabel === 'Answered');
assert('hint-capped: the capped score and why',
  q1.score.text === '50%' && q1.score.note === 'Capped at 50%: a hint was used' && q1.hintUsed);
assert('a hint that did not cap says only "Hint used"', q2.score.text === '25%' && q2.score.note === 'Hint used');
assert('the follow-up is kept with its answer', q1.followUp.answer === 'Static friction, until it slips.' && q0.followUp === null);
assert('covered, partly and missed: words and chip classes',
  q0.keyPoints[0].label === 'Covered' && q0.keyPoints[0].chip === 'lc-chip-covered'
  && q2.keyPoints[0].label === 'Partly' && q2.keyPoints[0].chip === 'lc-chip-partly_correct'
  && q2.keyPoints[1].label === 'Missed' && q2.keyPoints[1].chip === 'lc-chip-not_covered');
assert('the student\'s quotes are kept', q2.keyPoints[0].quotes[0] === 'how rough');
assert('each key point links to its lecture line, naming the lecture in multi mode',
  q1.keyPoints[1].links[0].href === '/observe?id=lec-friction&seg=41' && q1.keyPoints[1].links[0].label.endsWith('Friction'));
assert('skipped and did not know score 0% and count',
  q3.statusLabel === 'Skipped' && q3.score.text === '0%' && q4.statusLabel === 'Did not know' && q4.answer === 'I do not know.');
assert('an answer the scorer could not use: "Not scored", key points too',
  q5.score.text === '—' && q5.score.note === 'Not scored' && q5.keyPoints[0].label === 'Not scored' && q5.keyPoints[0].chip === 'lc-chip-unverified');
assert('not answered and not asked: no score, "Not counted"',
  q6.score.note === 'Not counted' && q6.statusLabel.startsWith('Not answered') && q7.statusLabel === 'Not asked' && q7.answer === null);
assert('scoring corrections and the plan notice are kept',
  v.corrections[0] === '1 × quote not found -> missed' && v.notice === 'only 9 questions could be grounded');
assert('who ended it, in words', v.endedBy === 'You ended it');

// --- single mode, nothing counted ---
const e = buildResultsView(EMPTY_SINGLE_REPORT, opts);
assert('nothing counted: "No score." instead of a number', e.headline.lead === 'No score.' && e.headline.accent === 'Nothing was answered.');
assert('single mode: no per-lecture breakdown', !e.multi && e.perLecture.length === 0);
assert('single mode: sources are topic and concept', e.questions[0].sources[0] === 'Momentum · Momentum');
assert('single mode: the link label does not name a lecture', e.questions[0].keyPoints[0].links[0].label === 'See where it was taught');
assert('empty lists stay empty', e.strongest.length === 0 && e.revise.length === 0 && e.corrections.length === 0);

// --- scoreOf alone, and an unknown version ---
assert('scoreOf: counted with no hint', scoreOf({ counted: true, score_pct: 75, hint_used: false, capped_by_hint: false }).note === null);
{
  // The same concept twice in one lecture (two topics): rows must keep distinct React keys.
  const twice = { concept: 'Friction', lecture_id: 'l', title: 'Physics', topic: 'A', score_pct: 20, segment_ids: [1] };
  const dup = buildResultsView({
    ...MULTI_REPORT,
    summary: { ...MULTI_REPORT.summary, weakest: [twice, { ...twice, topic: 'B' }], revise_next: [twice, { ...twice, topic: 'B' }] },
  }, opts);
  assert('the same concept twice gets two different keys',
    dup.weakest[0].key !== dup.weakest[1].key && dup.revise[0].key !== dup.revise[1].key);
}
assert('an unknown report version is "outdated", not drawn', buildResultsView({ ...MULTI_REPORT, version: 2 }, opts).outdated);
assert('no report at all is "outdated"', buildResultsView(null, opts).outdated);

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
