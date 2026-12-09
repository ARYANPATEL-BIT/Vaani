/* global process */
/**
 * interviewState.test.js -- which screen an interview shows and when the
 * page keeps polling, on the REAL module. No server, no browser, no React.
 * Run with:
 *   node frontend/src/interview/interviewState.test.js
 *
 * This covers the HTTP states of docs/contracts.md 7.1. The live session's
 * socket events (SHARED PROTOCOL v0.14) are sessionState.test.js's.
 */

import { PLANNED_INTERVIEW } from './interviewFixtures.js';
import { fetchInterview, plannedView, pollAgain, screenFor, shouldPoll, stepFor } from './interviewState.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// --- state -> screen ---
const expected = {
  planning: 'planning', plan_failed: 'plan_failed', planned: 'planned', live: 'live',
  scoring: 'scoring', score_failed: 'score_failed', scored: 'scored',
};
for (const [state, screen] of Object.entries(expected)) {
  assert(`${state} shows the ${screen} screen`, screenFor(state) === screen);
}
assert('a state this page does not know shows "unknown"', screenFor('paused') === 'unknown');

// --- polling ---
assert('polls while planning, live and scoring', shouldPoll('planning') && shouldPoll('live') && shouldPoll('scoring'));
assert('stops once settled', ['plan_failed', 'planned', 'score_failed', 'scored'].every((s) => !shouldPoll(s)));
assert('a failed request while planning or scoring: ask again',
  pollAgain(undefined, 'planning') && pollAgain(undefined, 'scoring'));
assert('a failed first request (nothing known yet): stop', !pollAgain(undefined, undefined));
assert('an answer decides, whatever was known', !pollAgain('planned', 'planning') && pollAgain('scoring', 'planned'));
assert('a failed request on a settled interview: stop', !pollAgain(undefined, 'scored'));

// --- the header dial ---
assert('pick and settings are steps 1 and 2', stepFor('pick') === 0 && stepFor('settings') === 1);
assert('planning, planned and plan failed sit on "Interview"',
  ['planning', 'planned', 'plan_failed'].every((s) => stepFor(s) === 2));
assert('scoring, score failed and scored sit on "Report"',
  ['scoring', 'score_failed', 'scored'].every((s) => stepFor(s) === 3));

// --- the planned screen ---
const v = plannedView(PLANNED_INTERVIEW);
assert('counts the planned questions and remembers how many were asked for', v.count === 2 && v.asked === 10);
assert('fewer than asked: short, with the server\'s notice word for word',
  v.short && v.notice === 'only 9 questions could be grounded');
assert('never the questions themselves: they wait for the session', !('questions' in v));
const single = plannedView({
  ...PLANNED_INTERVIEW, mode: 'single', notice: null, settings: { ...PLANNED_INTERVIEW.settings, question_count: 2 },
});
assert('as many as asked for: not short, no notice', !single.short && single.notice === null);

// --- live ---
assert('live has its own screen (the session, or "in progress")', screenFor('live') === 'live');
assert('live is polled (until the server says scoring)', shouldPoll('live') && pollAgain(undefined, 'live'));
assert('live sits on "Interview" in the dial', stepFor('live') === 2);

// --- one load: the interview, and its report once scored ---
const ok = (body) => async () => ({ status: 200, body, error: null });
const bad = (error) => async () => ({ status: 500, body: null, error });
{
  const planning = await fetchInterview('iv', { getInterview: ok({ state: 'planning' }), getReport: bad('never asked') });
  assert('not scored: the interview, no report asked for, no error',
    planning.interview.state === 'planning' && planning.report === null && planning.error === null);
  const scored = await fetchInterview('iv', { getInterview: ok({ state: 'scored' }), getReport: ok({ version: 2 }) });
  assert('scored: the interview and its report, no error', scored.report.version === 2 && scored.error === null);
  const OUTDATED = 'This report was made by an earlier version of Vaani and can no longer be shown.';
  const old = await fetchInterview('iv', { getInterview: ok({ state: 'scored' }), getReport: bad(OUTDATED) });
  assert('an old v1 report (409 INTERVIEW_REPORT_OUTDATED): the server\'s "outdated" message is shown',
    old.report === null && old.error === OUTDATED);
  const noReport = await fetchInterview('iv', { getInterview: ok({ state: 'scored' }), getReport: bad('Report unavailable.') });
  assert('scored but the report failed: the error is KEPT (not "another version")',
    noReport.interview.state === 'scored' && noReport.report === null && noReport.error === 'Report unavailable.');
  const gone = await fetchInterview('iv', { getInterview: bad('No such interview.'), getReport: ok({}) });
  assert('the interview could not be read: only the error', gone.interview === null && gone.error === 'No such interview.');
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
