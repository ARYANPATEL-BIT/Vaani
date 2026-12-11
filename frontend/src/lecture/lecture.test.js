/* global process */
/**
 * lecture.test.js -- the pure logic of lecture mode, on the REAL modules.
 * No server, no browser. Run with:  node frontend/src/lecture/lecture.test.js
 *
 * Covers: timestamp formatting; form validation (topics without minutes,
 * today's scope, expectations), the request body and the error summary; the chunk retry queue and its
 * per-chunk states; the API calls with a fake fetch and a fake
 * XMLHttpRequest. The report view and tape strip are in lectureReport.test.js.
 */

import { formatClock, formatHourMinute, formatMinutes, formatTimestamp, formatWhen } from './timeFormat.js';
import { emptyForm, errorSummary, planDateNote, toPayload, topicNameWarning, validateLecture } from './lectureForm.js';
import { isWakeLockSupported, keepAwake } from './wakeLock.js';
import { createChunkQueue } from './chunkQueue.js';
import { FORM_REJECTED, OFFLINE, createLecture, postChunk, uploadRecording } from './lectureApi.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// The app passes config.js's LECTURE_MAX_* values; the tests pass the same.
const LIMITS = { maxSpanMin: 180, maxTopics: 12, maxExpectations: 1000, maxScope: 300 };
const check = (form) => validateLecture(form, LIMITS);

// --- time formatting ---
assert('0 ms is 00:00', formatTimestamp(0) === '00:00');
assert('187 s is 03:07', formatTimestamp(187000) === '03:07');
assert('3723 s has hours', formatTimestamp(3723000) === '1:02:03');
assert('bad input is 00:00', formatTimestamp(undefined) === '00:00');
assert('minutes keep one decimal', formatMinutes(12.46) === '12.5 min');
assert('whole minutes have no .0', formatMinutes(3) === '3 min');
assert('90 min stays minutes', formatMinutes(90) === '90 min');
assert('over 90 is hours and minutes', formatMinutes(130) === '2 h 10 min' && formatMinutes(91) === '1 h 31 min');
assert('whole hours have no "0 min"', formatMinutes(120) === '2 h');
assert('hours round to whole minutes', formatMinutes(125.6) === '2 h 6 min');
assert('clock pads minutes', formatClock(307) === '05:07');
// A time without an offset is read as local time, so these hold in any zone.
assert('scheduled time reads "3 Dec 2026, 10:00"', formatWhen('2026-12-03T10:00') === '3 Dec 2026, 10:00');
assert('hour and minute', formatHourMinute('2026-12-03T09:05') === '09:05');

// --- form validation ---
const good = {
  title: 'Newton', subject: 'Physics', audience: 'Class 9', expectations: 'explain and apply the laws',
  start: '2026-12-03T10:00', end: '2026-12-03T10:05', topics: [{ name: 'First law', scope: '' }], consent: true,
};
assert('a good form is valid', check(good).valid);
{
  // Local times, so these hold in any time zone.
  const f = emptyForm(new Date(2026, 11, 4, 10, 2, 30));
  assert('default start: today, rounded up to the next 5 minutes', f.start === '2026-12-04T10:05');
  assert('default end: start + 50 min', f.end === '2026-12-04T10:55');
  assert('a start already on 5 minutes stays', emptyForm(new Date(2026, 11, 4, 10, 5, 0)).start === '2026-12-04T10:05');
  assert('10:58 rounds up into the next hour', emptyForm(new Date(2026, 11, 4, 10, 58)).start === '2026-12-04T11:00');
  const late = emptyForm(new Date(2026, 11, 4, 23, 40));
  assert('a late default end stops at 23:59 the same day', late.start === '2026-12-04T23:40' && late.end === '2026-12-04T23:59');
  assert('the defaults pass the date checks', !check({ ...good, start: f.start, end: f.end }).errors.end && !check({ ...good, start: late.start, end: late.end }).errors.end);
}
assert('end on another day is refused',
  check({ ...good, end: '2026-12-04T09:00' }).errors.end === 'The end must be on the same day as the start.');
assert('exactly 180 min is allowed', !check({ ...good, end: '2026-12-03T13:00' }).errors.end);
assert('over 180 min is refused',
  check({ ...good, end: '2026-12-03T13:05' }).errors.end === 'The end must be at most 3 h after the start.');
{
  const now = new Date(2026, 11, 4, 15, 0);
  assert('date note: none for today', planDateNote('2026-12-04T09:00', now) === null);
  assert('date note: days ago', planDateNote('2026-12-02T10:00', now) === 'Planned for 2 Dec, 2 days ago');
  assert('date note: in days', planDateNote('2026-12-06T10:00', now) === 'Planned for 6 Dec, in 2 days');
  assert('date note: yesterday and tomorrow', planDateNote('2026-12-03T10:00', now).endsWith('yesterday')
    && planDateNote('2026-12-05T10:00', now).endsWith('tomorrow'));
  assert('date note: none before a date is picked', planDateNote('', now) === null);
}
assert('an empty form is not valid', !check(emptyForm()).valid);
const e1 = check({ ...good, consent: false }).errors;
assert('consent is required', e1.consent && Object.keys(e1).length === 1);
assert('blank title is refused', check({ ...good, title: '  ' }).errors.title);
assert('end before start is refused', check({ ...good, end: '2026-12-03T09:00' }).errors.end);
assert('end equal to start is refused', check({ ...good, end: good.start }).errors.end);
assert('no topics is refused', check({ ...good, topics: [] }).errors.topics);
const long = 'x'.repeat(301);
const rows = check({ ...good, topics: [{ name: '', scope: long }, { name: 'ok', scope: 'only the idea today' }] }).errors.rows;
assert('row errors are per row: a name, and a scope over 300', rows[0].name && rows[0].scope && !rows[1].name && !rows[1].scope);
assert('a topic needs no minutes: name only is valid', check({ ...good, topics: [{ name: 'First law', scope: '' }] }).valid);
assert('a 300-character scope is allowed', check({ ...good, topics: [{ name: 'a', scope: 'y'.repeat(300) }] }).valid);
assert('at most 12 topics', check({ ...good, topics: Array.from({ length: 13 }, () => ({ name: 'a', scope: '' })) }).errors.topics === 'At most 12 topics.'
  && check({ ...good, topics: Array.from({ length: 12 }, () => ({ name: 'a', scope: '' })) }).valid);
assert('expectations are optional: empty is valid', check({ ...good, expectations: ' ' }).valid);
assert('expectations over 1000 characters are refused', check({ ...good, expectations: 'e'.repeat(1001) }).errors.expectations);
assert('a fresh form has one empty topic, no minutes', JSON.stringify(emptyForm().topics) === '[{"name":"","scope":""}]');
const payload = toPayload({ ...good, title: ' Newton ', topics: [{ name: ' First law ', scope: ' only the definition ' }] });
assert('payload trims, adds purpose and expectations, sends scope_note',
  payload.title === 'Newton' && payload.scheduled_start === good.start && payload.purpose === 'classroom'
  && payload.expectations === 'explain and apply the laws'
  && JSON.stringify(payload.topics) === '[{"name":"First law","scope_note":"only the definition"}]');
assert('no planned minutes anywhere in the body', !JSON.stringify(payload).includes('minutes'));
assert('a fresh form asks for an English report', emptyForm().reportLanguage === 'en');
assert('the report language is sent as report_language',
  toPayload({ ...good, reportLanguage: 'hi' }).report_language === 'hi' && toPayload({ ...good, reportLanguage: 'en' }).report_language === 'en');
assert('error summary names the field and the row',
  errorSummary({ rows: [{}, {}, {}, { scope: 'x' }] }) === '1 thing to fix: topic 04 scope');
assert('error summary names expectations', errorSummary({ expectations: 'x' }) === '1 thing to fix: expectations');
assert('error summary counts several', errorSummary({ title: 'x', consent: 'y' }) === '2 things to fix: title, consent');
assert('no errors, no summary', errorSummary({}) === '');

// --- chunk queue ---
{
  const log = [];
  let failNext = 1;
  const q = createChunkQueue({
    send: async (item) => {
      log.push(item.seq);
      if (failNext > 0) { failNext -= 1; return { ok: false }; }
      return { ok: true };
    },
  });
  q.add({ seq: 0 });
  await q.drain();
  assert('a failed chunk stays waiting', q.stats().waiting === 1 && q.stats().sent === 0);
  q.add({ seq: 1 });
  await q.drain();
  assert('the next drain sends the old one again, then the new one',
    q.stats().sent === 2 && q.stats().waiting === 0 && log.join() === '0,0,1');
  assert('total counts every chunk once', q.stats().total === 2);
  assert('per-chunk states, by seq', q.stats().states.join() === 'sent,sent');
}
{
  const q = createChunkQueue({ send: async () => ({ ok: false, retry: false }) });
  q.add({ seq: 0 });
  await q.drain();
  assert('a refused chunk is dropped and counted failed', q.stats().waiting === 0 && q.stats().failed === 1);
}
{
  let calls = 0;
  const q = createChunkQueue({ send: async () => { calls += 1; return { ok: calls >= 3 }; } });
  q.add({ seq: 0 });
  let pauses = 0;
  const done = await q.drainAll(5, async () => { pauses += 1; });
  assert('drainAll retries until sent', done && calls === 3 && pauses === 2);
  const stuck = createChunkQueue({ send: async () => ({ ok: false }) });
  stuck.add({ seq: 0 });
  assert('drainAll gives up after its attempts', (await stuck.drainAll(2, async () => {})) === false);
}
{
  let inside = 0;
  let maxInside = 0;
  const q = createChunkQueue({
    send: async () => { inside += 1; maxInside = Math.max(maxInside, inside); await Promise.resolve(); inside -= 1; return { ok: true }; },
  });
  q.add({ seq: 0 }); q.add({ seq: 1 });
  await Promise.all([q.drain(), q.drain()]);
  assert('two drains at once do not send in parallel', maxInside === 1 && q.stats().sent === 2);
}

// --- API calls ---
function fakeFetch(status, body) {
  const calls = [];
  const fn = async (url, options) => {
    calls.push({ url, options });
    return { status, ok: status < 300, json: async () => { if (body === undefined) throw new SyntaxError('x'); return body; } };
  };
  fn.calls = calls;
  return fn;
}
{
  const f = fakeFetch(201, { id: 'a' });
  const res = await createLecture({ title: 't' }, { fetchFn: f });
  assert('create posts JSON', f.calls[0].url === '/api/lectures' && f.calls[0].options.method === 'POST'
    && f.calls[0].options.headers['Content-Type'] === 'application/json' && res.body.id === 'a');
}
{
  const f = fakeFetch(202, { seq: 3, duplicate: false });
  const blob = { size: 5 };
  await postChunk('abc', { seq: 3, offsetMs: 90000.4, blob }, { fetchFn: f });
  assert('chunk goes to /chunks with seq and offset_ms, raw body',
    f.calls[0].url === '/api/lectures/abc/chunks?seq=3&offset_ms=90000' && f.calls[0].options.body === blob);
}
{
  const f = fakeFetch(409, { type: 'error', code: 'LECTURE_CONFLICT', message: 'This lecture is finished.' });
  const res = await postChunk('abc', { seq: 0, offsetMs: 0, blob: {} }, { fetchFn: f });
  assert('the backend message is used as is', res.error === 'This lecture is finished.' && res.status === 409);
}
{
  const f = fakeFetch(422, { detail: [{ msg: 'field required' }] });
  const res = await createLecture({}, { fetchFn: f });
  assert("FastAPI 422 detail is not shown: the plain sentence", res.error === FORM_REJECTED);
  const down = await createLecture({}, { fetchFn: async () => { throw new TypeError('net'); } });
  assert('no answer is OFFLINE', down.error === OFFLINE && down.status === null);
  const page = await createLecture({}, { fetchFn: fakeFetch(200, undefined) });
  assert('a 200 without JSON is OFFLINE', page.error === OFFLINE);
}
{
  const xhr = {
    upload: {}, status: 202, responseText: '{"chunks":2,"duration_ms":60000}',
    open(m, u) { this.m = m; this.u = u; },
    send(file) { this.file = file; this.upload.onprogress({ lengthComputable: true, loaded: 50, total: 100 }); this.onload(); },
  };
  const seen = [];
  const res = await uploadRecording('abc', 'FILE', { onProgress: (p) => seen.push(p), xhr });
  assert('upload posts the raw file and reports progress',
    xhr.m === 'POST' && xhr.u === '/api/lectures/abc/upload' && xhr.file === 'FILE'
    && seen[0] === 0.5 && res.body.chunks === 2 && res.error === null);
  await uploadRecording('abc', 'FILE', { recordingStartedAt: '2026-12-04T10:05', xhr });
  assert('a start time goes along as recording_started_at',
    xhr.u === '/api/lectures/abc/upload?recording_started_at=2026-12-04T10%3A05');
}

// --- topic names: a warning under 3 words (never an error) ---
assert('1 word: warning', topicNameWarning('Inertia', 3) === 'Under 3 words. Name it the way you would say it in class.');
assert('2 words: warning', topicNameWarning('  First   law ', 3) !== null);
assert("3 words: none (\"Newton's first law\")", topicNameWarning("Newton's first law", 3) === null);
assert('empty: none (that is the error\'s job)', topicNameWarning('   ', 3) === null);
const shortTopic = { ...good, topics: [{ name: 'Inertia', scope: '' }] };
assert('a short topic name still validates', check(shortTopic).valid === true);

// --- the screen wake lock (fakes for navigator and document) ---
function fakeDoc() {
  const listeners = new Set();
  return {
    visibilityState: 'visible',
    addEventListener: (t, f) => { if (t === 'visibilitychange') listeners.add(f); },
    removeEventListener: (t, f) => { if (t === 'visibilitychange') listeners.delete(f); },
    show(state) { this.visibilityState = state; listeners.forEach((f) => f()); },
    listeners,
  };
}
function fakeNav() {
  const nav = { requests: 0, released: 0 };
  nav.wakeLock = { request: async () => { nav.requests += 1; return { release: async () => { nav.released += 1; } }; } };
  return nav;
}
const tick = () => new Promise((r) => setTimeout(r, 0));
assert('no wakeLock in navigator: unsupported', isWakeLockSupported({}) === false);
assert('wakeLock.request present: supported', isWakeLockSupported(fakeNav()) === true);
{
  const nav = fakeNav();
  const doc = fakeDoc();
  const lock = keepAwake(nav, doc);
  await tick();
  assert('recording starts: the lock is taken', nav.requests === 1);
  doc.show('hidden');
  await tick();
  assert('tab hidden: no new request', nav.requests === 1);
  doc.show('visible');
  await tick();
  assert('tab visible again: the lock is taken again', nav.requests === 2);
  lock.stop();
  await tick();
  assert('recording stops: released, listener removed', nav.released === 1 && doc.listeners.size === 0);
}
{
  const doc = fakeDoc();
  const lock = keepAwake({ wakeLock: { request: async () => { throw new Error('battery saver'); } } }, doc);
  await tick();
  let threw = false;
  try { lock.stop(); } catch { threw = true; }
  assert('a refused request is not an error', threw === false);
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
