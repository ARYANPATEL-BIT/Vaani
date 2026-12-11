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
import { buildResultsView, formatPct, marksOf, scoreOf, verdictOf } from './resultsView.js';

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
  v.counts.answered === '5 / 8' && v.counts.skipped === '1' && v.counts.hints === '2');
assert('counts: the rest in one line', v.counts.rest === '1 not answered · 1 not asked · 1 not scored');
assert('counts: how many questions count', v.counts.counted === '6 of 8 questions count towards the score');

// --- the summary: strong, weak, focus next, missing, wrong ---
assert('multi: the per-lecture breakdown, with bar widths', v.multi && v.perLecture.length === 2
  && v.perLecture[0].score === '70%' && v.perLecture[0].width === 70 && v.perLecture[1].questions === '3 questions');
assert('strong and weak: the concept, where (lecture and topic in multi mode), the score',
  v.strong[0].concept === 'Inertia' && v.strong[0].where === "Newton's laws · Newton's first law"
  && v.weak[0].concept === 'Static friction' && v.weak[0].score === '25%');
assert('focus next: lowest first as the server sent it, with its key points',
  v.focusNext.map((c) => c.concept).join() === 'Static friction,F = ma' && v.focusNext[0].keyPoints[0] === 'The normal force');
assert('focus next links to each lecture line, labelled with its time',
  v.focusNext[0].links.map((l) => `${l.label} ${l.href}`).join(' | ')
    === 'at 02:10 /observe?id=lec-friction&seg=43 | at 02:15 /observe?id=lec-friction&seg=44');
assert('focus next with no lines has no link', v.focusNext[1].links.length === 0);
assert('what was missing: the concept and the key points left out',
  v.missing[0].concept === 'Static friction' && v.missing[0].keyPoints.join() === 'The normal force');
assert('what was wrong: the question, the student\'s words, why, the correct version, a link',
  v.wrong[0].question === 'Q03' && v.wrong[0].quote === 'static friction is always the same'
  && v.wrong[0].correct.startsWith('Static friction matches') && v.wrong[0].links[0].href === '/observe?id=lec-friction&seg=42'
  && v.wrong[0].links[0].label === 'at 02:05');

// --- the question cards ---
const [q0, q1, q2, q3, q4, q5, q6, q7] = v.questions;
assert('numbered from 01, with type and difficulty words', q0.no === '01' && q0.tags.join() === 'Scenario,Easy');
assert('multi: sources name the lecture', q1.sources.join(' | ') === "Newton's laws · Net force | Friction · Static friction");
assert('verdict badges: words and chip classes',
  q0.verdict.label === 'Correct' && q0.verdict.chip === 'lc-chip-correct'
  && q2.verdict.label === 'Incorrect' && q2.verdict.chip === 'lc-chip-incorrect'
  && q4.verdict.label === 'Partly correct' && q4.verdict.chip === 'lc-chip-partly_correct'
  && q3.verdict.label === 'Not answered' && q5.verdict.label === 'Not scored');
assert('a wrong statement makes a full score "partly correct", and the card lists it',
  q4.score.text === '100%' && q4.verdict.label === 'Partly correct' && q4.wrong[0].quote === 'heavier things have less of it'
  && q4.wrong[0].links.length === 0);
assert('hint-capped: the capped score and why, still "correct"',
  q1.score.text === '50%' && q1.score.note === 'Capped at 50%: a hint was used' && q1.verdict.label === 'Correct');
assert('a hint that did not cap says only "Hint used"', q2.score.note === 'Hint used');
assert('key points marked in one line', q2.marks === '1 partly · 1 missed' && q0.marks === '1 covered');
assert('outline: covered, partly and missed, with chips, quotes and taught-at links',
  q2.keyPoints[0].label === 'Partly' && q2.keyPoints[0].chip === 'lc-chip-partly_correct' && q2.keyPoints[0].quotes[0] === 'how rough'
  && q2.keyPoints[1].chip === 'lc-chip-not_covered' && q2.keyPoints[1].links[0].href === '/observe?id=lec-friction&seg=43');
assert('how to improve is kept', q2.improve[0].startsWith('Name both factors') && q0.improve[0] === 'Clear and complete.');
assert('skipped: 0%, no answer, its status shown', q3.score.text === '0%' && q3.answer === null && q3.statusLabel === 'Skipped');
assert('an answer the scorer could not use: "Not scored", key points too',
  q5.score.note === 'Not scored' && q5.keyPoints[0].label === 'Not scored' && q5.keyPoints[0].chip === 'lc-chip-unverified' && q5.marks === '');
assert('not answered and not asked: no score, "Not counted"',
  q6.score.note === 'Not counted' && q6.statusLabel.startsWith('Not answered') && q7.statusLabel === 'Not asked');
assert('scoring corrections and the plan notice are kept',
  v.corrections[0] === '1 × quote not found -> missed' && v.notice === 'only 8 questions could be grounded');
assert('who ended it, in words', v.endedBy === 'You ended it');

// --- single mode, nothing counted ---
const e = buildResultsView(EMPTY_SINGLE_REPORT, opts);
assert('nothing counted: "No score." instead of a number', e.headline.lead === 'No score.' && e.headline.accent === 'Nothing was answered.');
assert('single mode: no per-lecture breakdown, where is the topic alone',
  !e.multi && e.perLecture.length === 0 && e.questions[0].sources[0] === 'Momentum · Momentum');
assert('empty lists stay empty', e.strong.length === 0 && e.focusNext.length === 0 && e.wrong.length === 0 && e.corrections.length === 0);

// --- helpers alone, keys, and versions ---
assert('scoreOf: counted with no hint', scoreOf({ counted: true, score_pct: 75, hint_used: false, capped_by_hint: false }).note === null);
assert('verdictOf: an unknown verdict is shown as it comes', verdictOf('odd').label === 'odd');
assert('marksOf: nothing scored is an empty line', marksOf([{ result: null }]) === '');
{
  // The same concept twice (two topics): rows must keep distinct React keys.
  const twice = { concept: 'Friction', lecture_id: 'l', title: 'Physics', topic: 'A', score_pct: 20, key_points: [], lines: [] };
  const dup = buildResultsView({ ...MULTI_REPORT, summary: { ...MULTI_REPORT.summary, weak: [twice, { ...twice, topic: 'B' }],
    focus_next: [twice, { ...twice, topic: 'B' }] } }, opts);
  assert('the same concept twice gets two different keys', dup.weak[0].key !== dup.weak[1].key && dup.focusNext[0].key !== dup.focusNext[1].key);
}
assert('an old version 1 report is "outdated", not drawn', buildResultsView({ ...MULTI_REPORT, version: 1 }, opts).outdated);
assert('no report at all is "outdated"', buildResultsView(null, opts).outdated);

// --- follow-ups ---
{
  const asked = v.questions.find((q) => q.text === 'What is inertia?');
  assert('a question with a follow-up shows the follow-up and the answer to it',
    asked.followUp === 'What does that mean for a heavy box?' && asked.followUpAnswer === 'It is harder to start moving.');
  assert('a question with none (or a report from before follow-ups) shows none',
    v.questions.filter((q) => q.followUp === null && q.followUpAnswer === null).length === v.questions.length - 1);
  const unanswered = buildResultsView({ ...MULTI_REPORT, questions: MULTI_REPORT.questions.map((q) => (
    q.text === 'What is inertia?' ? { ...q, follow_up_answer: null } : q)) }, opts);
  const left = unanswered.questions.find((q) => q.text === 'What is inertia?');
  assert('a follow-up left unanswered: the question is still shown, its answer null',
    left.followUp === 'What does that mean for a heavy box?' && left.followUpAnswer === null);
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
