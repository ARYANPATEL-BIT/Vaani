/* global process */
/**
 * setup.test.js -- the interview setup screen's rules and the API calls, on
 * the REAL modules with a fake fetch. No server, no browser, no React. Run with:
 *   node frontend/src/interview/setup.test.js
 *
 * Covers: picker rows (greyed out with the server's reason), the lecture
 * limit and its message, settings validation at and past each bound, the
 * create body, and every route's URL and method.
 */

import {
  createInterview, endInterview, getInterview, getReport, listInterviews, listPickable, reportMarkdownUrl, scoreAgain,
} from './interviewApi.js';
import { DEFAULT_SETTINGS, FOLLOW_UPS } from './interviewContent.js';
import { PICKABLE } from './interviewFixtures.js';
import {
  checkSettings, createPayload, keepSelectable, noneSelectable, pickerRows, toggleLecture,
} from './setup.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const LIMITS = { maxLectures: 8, minQuestions: 5, maxQuestions: 15 };

// --- picker rows ---
const rows = pickerRows(PICKABLE);
assert('one row per lecture, numbered from 01, in the server order',
  rows.map((r) => r.no).join() === '01,02,03,04' && rows[0].title === "Newton's laws");
assert('a selectable row: no reason, concepts counted', rows[0].selectable && rows[0].reason === null && rows[0].concepts === '7 concepts');
assert('one concept is singular', rows[3].concepts === '1 concept');
assert('greyed out with the server\'s reason, word for word',
  !rows[1].selectable && rows[1].reason === 'needs re-analysis' && !rows[2].selectable && rows[2].reason === 'analysis failed');
assert('a greyed-out row shows no concept count', rows[1].concepts === null);
assert('the date is a day, not a time', rows[0].date.includes('2026') && !rows[0].date.includes(':'));

// --- nothing can be picked ---
const locked = pickerRows(PICKABLE.map((l) => ({ ...l, selectable: false, reason: l.reason ?? 'needs re-analysis' })));
assert('every lecture greyed out: the page says none can be used', noneSelectable(locked));
assert('one lecture selectable: no such sentence', !noneSelectable(rows));
assert('no lectures at all: not this sentence (the empty one instead)', !noneSelectable([]));

// --- picking, and the limit ---
const pick = (selected, id) => toggleLecture(selected, { id, selectable: true }, LIMITS);
let sel = [];
for (const id of ['1', '2', '3', '4', '5', '6', '7', '8']) sel = pick(sel, id).selected;
assert('eight lectures can be picked', sel.length === 8);
const ninth = pick(sel, '9');
assert('the ninth is refused, with a short message naming the limit',
  ninth.selected.length === 8 && ninth.message.includes('up to 8'));
assert('a refusal does not change the list it was given', ninth.selected === sel);
const unticked = pick(sel, '3');
assert('unticking removes it and clears the message', unticked.selected.length === 7 && !unticked.selected.includes('3') && unticked.message === null);
assert('after unticking, another can be picked', pick(unticked.selected, '9').selected.length === 8);
const grey = toggleLecture([], rows[1], LIMITS);
assert('a greyed-out lecture never gets picked', grey.selected.length === 0 && grey.message === null);
assert('toggling never changes the array it was given', sel.length === 8);

// --- the list read again (after the server refused Create) ---
const stillOk = ['a', 'd'];
assert('picks still selectable are kept, as the same array', keepSelectable(stillOk, rows) === stillOk);
assert('a pick now greyed out is dropped', keepSelectable(['a', 'b'], rows).join() === 'a');
assert('a pick no longer listed is dropped', keepSelectable(['a', 'zz'], rows).join() === 'a');

// --- settings ---
const good = { lectureIds: ['a'], ...DEFAULT_SETTINGS };
assert('the defaults with one lecture are valid', Object.keys(checkSettings(good, LIMITS)).length === 0);
assert('the default is 10 questions, mixed, English, voice, follow-up questions on',
  DEFAULT_SETTINGS.questionCount === 10 && DEFAULT_SETTINGS.difficulty === 'mixed'
  && DEFAULT_SETTINGS.answerLanguage === 'en' && DEFAULT_SETTINGS.input === 'voice'
  && DEFAULT_SETTINGS.followUps === true);
assert('the follow-up toggle offers exactly on and off',
  JSON.stringify(FOLLOW_UPS.map((o) => o.id)) === JSON.stringify([true, false]));
const countError = (n) => checkSettings({ ...good, questionCount: n }, LIMITS).questionCount;
assert('5 and 15 questions are allowed, also as the input\'s text', !countError(5) && !countError(15) && !countError('12'));
assert('4, 16, 7.5, empty and words are refused with the range',
  [4, 16, 7.5, '', 'ten'].every((n) => countError(n) === 'Choose a whole number from 5 to 15.'));
assert('no lecture is refused', checkSettings({ ...good, lectureIds: [] }, LIMITS).lectures === 'Pick at least one lecture.');
assert('nine lectures are refused', checkSettings({ ...good, lectureIds: Array(9).fill('x') }, LIMITS).lectures === 'At most 8 lectures.');
const bad = checkSettings({ ...good, difficulty: 'expert', answerLanguage: 'fr', input: 'sign' }, LIMITS);
assert('an unknown difficulty, language or input is refused', Boolean(bad.difficulty && bad.answerLanguage && bad.input));
for (const d of ['easy', 'medium', 'hard', 'mixed']) {
  assert(`difficulty ${d} is allowed`, !checkSettings({ ...good, difficulty: d }, LIMITS).difficulty);
}
for (const l of ['en', 'hi', 'hinglish']) {
  assert(`answer language ${l} is allowed`, !checkSettings({ ...good, answerLanguage: l }, LIMITS).answerLanguage);
}

// --- the create body ---
const body = createPayload({ lectureIds: ['a', 'd'], questionCount: '12', difficulty: 'hard', answerLanguage: 'hinglish', input: 'text', followUps: false });
assert('the body uses the contract\'s names, the count as a number',
  JSON.stringify(body) === JSON.stringify({ lecture_ids: ['a', 'd'], question_count: 12, difficulty: 'hard', answer_language: 'hinglish', input: 'text', follow_ups: false }));
assert('the follow-up toggle sends follow_ups as it is set',
  createPayload({ ...good, followUps: true }).follow_ups === true);

// --- the calls, with a fake fetch ---
const seen = [];
const fakeFetch = (status, reply) => async (url, options) => {
  seen.push({ url, method: options.method, body: options.body });
  return { ok: status < 300, status, json: async () => reply };
};
{
  await listPickable({ fetchFn: fakeFetch(200, []) });
  assert('pickable lectures: GET /api/interviews/lectures', seen.at(-1).url === '/api/interviews/lectures' && seen.at(-1).method === 'GET');
  const made = await createInterview(body, { fetchFn: fakeFetch(202, { id: 'iv', state: 'planning' }) });
  assert('create: POST /api/interviews with the JSON body',
    seen.at(-1).url === '/api/interviews' && seen.at(-1).method === 'POST' && JSON.parse(seen.at(-1).body).question_count === 12
    && made.body.id === 'iv');
  const tooBig = await createInterview(body, {
    fetchFn: fakeFetch(422, { type: 'error', code: 'INTERVIEW_TOO_LARGE', message: 'Too much material: pick fewer lectures.' }),
  });
  assert('a refusal shows the server\'s own words', tooBig.error === 'Too much material: pick fewer lectures.');
  await listInterviews({ fetchFn: fakeFetch(200, []) });
  assert('history: GET /api/interviews', seen.at(-1).url === '/api/interviews' && seen.at(-1).method === 'GET');
  await getInterview('a b', { fetchFn: fakeFetch(200, {}) });
  assert('one interview: id escaped', seen.at(-1).url === '/api/interviews/a%20b');
  await endInterview('iv', { fetchFn: fakeFetch(202, { state: 'scoring' }) });
  assert('end: POST .../end', seen.at(-1).url === '/api/interviews/iv/end' && seen.at(-1).method === 'POST');
  await scoreAgain('iv', { fetchFn: fakeFetch(202, { state: 'scoring' }) });
  assert('score again: POST .../score', seen.at(-1).url === '/api/interviews/iv/score' && seen.at(-1).method === 'POST');
  await getReport('iv', { fetchFn: fakeFetch(200, {}) });
  assert('report: GET .../report', seen.at(-1).url === '/api/interviews/iv/report' && seen.at(-1).method === 'GET');
  assert('markdown: a plain link to .../report.md', reportMarkdownUrl('iv') === '/api/interviews/iv/report.md');
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
