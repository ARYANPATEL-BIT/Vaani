/**
 * interviewState.js -- which screen an interview shows, as pure functions
 * of GET /api/interviews/{id} (docs/contracts.md 7.1). No React, no
 * config.js: node tests it (interviewState.test.js). InterviewDetail.jsx
 * only calls these.
 *
 *   screenFor     the interview's state -> the screen to draw
 *   shouldPoll    keep asking the server? (only while it is working)
 *   pollAgain     after one answer, or one failed request: ask again?
 *   stepFor       the header dial's step for that screen
 *   plannedView   the planned screen: how many questions, the notice, and
 *                 the questions as text
 *   fetchInterview  one load of the interview (and its report once scored),
 *                 keeping every error (InterviewDetail.jsx calls it)
 *
 * `live` has no screen of its own yet: the interview session on the socket
 * (SHARED PROTOCOL v0.14) is not built. Until it is, a live interview shows
 * the planned screen, whose "End and score" also ends a live one.
 */

import { LEVEL_LABEL, TYPE_LABEL } from './interviewContent.js';

const SCREENS = {
  planning: 'planning',
  plan_failed: 'plan_failed',
  planned: 'planned',
  live: 'planned',
  scoring: 'scoring',
  score_failed: 'score_failed',
  scored: 'scored',
};

/** A state this page does not know (a newer server) shows as "unknown". */
export function screenFor(state) {
  return SCREENS[state] ?? 'unknown';
}

/** The server is working: ask again after INTERVIEW_POLL_MS. */
export function shouldPoll(state) {
  return state === 'planning' || state === 'scoring';
}

/**
 * After one request: ask again? `answered` is the state the server just
 * gave, or undefined when the request failed; `known` is the last state it
 * gave before. A failed request does NOT end the polling while the
 * interview is known to be planning or scoring: one dropped request would
 * otherwise leave "Planning" on screen for good. A failure before any
 * answer (a wrong id, the server down) stops: there is nothing to wait for.
 */
export function pollAgain(answered, known) {
  return shouldPoll(answered ?? known);
}

/** Dial steps: 0 Pick, 1 Settings, 2 Interview, 3 Report. */
export function stepFor(screen) {
  if (screen === 'pick') return 0;
  if (screen === 'settings') return 1;
  if (screen === 'scoring' || screen === 'score_failed' || screen === 'scored') return 3;
  return 2;
}

/**
 * The planned screen. `short`: fewer questions than asked for; then the
 * server's `notice` ("only 9 questions could be grounded") says so, and the
 * page shows it before anything else.
 */
export function plannedView(interview) {
  const titles = Object.fromEntries(interview.lectures.map((l) => [l.lecture_id, l.title]));
  const multi = interview.mode === 'multi';
  const questions = interview.questions.map((q) => ({
    key: q.index,
    no: String(q.index + 1).padStart(2, '0'),
    text: q.text,
    tags: [TYPE_LABEL[q.type] ?? q.type, LEVEL_LABEL[q.difficulty] ?? q.difficulty],
    // Where the question comes from: the concept, and the lecture in multi mode.
    sources: q.sources.map((s) => (multi ? `${titles[s.lecture_id] ?? 'A lecture'} · ${s.concept}` : s.concept)),
  }));
  const asked = interview.settings.question_count;
  return {
    count: questions.length,
    asked,
    short: questions.length < asked,
    notice: interview.notice,
    questions,
  };
}

/**
 * One load: GET the interview and, once it is scored, its report, in the
 * same tick (so "scored" never shows without it). `api` is { getInterview,
 * getReport } from interviewApi.js; tests pass fakes. Never throws.
 * Returns { interview, report, error }:
 *   the interview could not be read   { interview: null, report: null, error }
 *   it was read, the report was not   { interview, report: null, error }
 *   everything was read               { interview, report (or null), error: null }
 * The second case used to lose its error, and the results screen then said
 * the report was "made by another version".
 */
export async function fetchInterview(id, api) {
  const res = await api.getInterview(id);
  if (res.error) return { interview: null, report: null, error: res.error };
  if (res.body.state !== 'scored') return { interview: res.body, report: null, error: null };
  const rep = await api.getReport(id);
  return { interview: res.body, report: rep.error ? null : rep.body, error: rep.error || null };
}
