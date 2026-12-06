/**
 * lectureForm.js -- check the "new lecture" form before it is sent, and turn
 * it into the JSON body of POST /api/lectures (docs/contracts.md section 5,
 * LECTURE API v0.4).
 *
 * The form's shape (what LectureForm.jsx keeps in state):
 *   { title, subject, audience, expectations,   // expectations: optional
 *     start, end,                          // <input type=datetime-local>, e.g. "2026-12-03T10:00"
 *     topics: [{ name, scope }],           // scope: optional "today's scope" note
 *     consent }
 *
 * A topic is a name and, optionally, what part of it this session covers
 * ("only the introduction today, the rest next class"). There are no planned
 * minutes: the report measures the time each topic took, and judges whether
 * a topic needed more by the concepts left out, not by a number typed here.
 *
 * The times are local text, "YYYY-MM-DDTHH:MM", so "same day" is simply the
 * same first 10 characters, whatever the time zone.
 *
 * validateLecture returns { valid, errors }. errors is empty when valid:
 *   errors.title / subject / audience / expectations / start / end / topics /
 *          consent                       one sentence each;
 *   errors.rows[i] = { name?, scope }    problems in topic row i.
 */

import { formatMinutes } from './timeFormat.js';

export const CONSENT_TEXT =
  'The class has been told it is recorded and analysed.';

const pad = (n) => String(n).padStart(2, '0');
/** A Date -> "2026-12-04T10:05", in the browser's own time (what
 *  <input type=datetime-local> holds). */
export const toLocalInput = (d) =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;

const DEFAULT_LENGTH_MIN = 50; // one class period: the default end is start + 50 min

export const emptyTopic = () => ({ name: '', scope: '' });

/** A fresh form. Start: now, rounded up to the next 5 minutes (10:02 ->
 *  10:05; 10:05:00 stays). End: start + 50 min, but never past 23:59 of the
 *  start's day, so the defaults always pass the same-day check. `now` is a
 *  parameter so tests can fix the clock. */
export function emptyForm(now = new Date()) {
  const start = new Date(now);
  if (start.getSeconds() || start.getMilliseconds()) start.setMinutes(start.getMinutes() + 1, 0, 0);
  start.setMinutes(Math.ceil(start.getMinutes() / 5) * 5); // 60 rolls over to the next hour
  let end = new Date(start.getTime() + DEFAULT_LENGTH_MIN * 60000);
  if (end.getDate() !== start.getDate()) end = new Date(start.getFullYear(), start.getMonth(), start.getDate(), 23, 59);
  return {
    title: '', subject: '', audience: '', expectations: '', reportLanguage: 'en',
    start: toLocalInput(start), end: toLocalInput(end),
    topics: [emptyTopic()], consent: false,
  };
}

/** The note under the dates when the start is not today, e.g. "Planned for
 *  2 Dec, 2 days ago". It never blocks: a lecture can be planned for later
 *  or written up after the fact. null when the start is today or not picked. */
export function planDateNote(start, now = new Date()) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(start ?? '');
  if (!m) return null;
  const day = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  // Whole calendar days; Math.round absorbs a daylight-saving hour.
  const diff = Math.round((day - today) / 86400000);
  if (diff === 0) return null;
  const opts = { day: 'numeric', month: 'short' };
  if (day.getFullYear() !== today.getFullYear()) opts.year = 'numeric';
  let when = `in ${diff} days`;
  if (diff === 1) when = 'tomorrow';
  else if (diff === -1) when = 'yesterday';
  else if (diff < 0) when = `${-diff} days ago`;
  return `Planned for ${day.toLocaleDateString('en-GB', opts)}, ${when}`;
}

/** limits: from config.js (LECTURE_MAX_SPAN_MIN, LECTURE_MAX_TOPICS,
 *  LECTURE_MAX_EXPECTATIONS_CHARS, LECTURE_MAX_SCOPE_CHARS), passed in so
 *  node can test this without the browser's config. */
export function validateLecture(form, { maxSpanMin, maxTopics, maxExpectations, maxScope }) {
  const errors = {};
  for (const field of ['title', 'subject', 'audience']) {
    if (!form[field].trim()) errors[field] = 'Required.';
  }
  // Optional: left empty, the server infers them from the plan. Only too long is wrong.
  if (form.expectations.trim().length > maxExpectations) {
    errors.expectations = `At most ${maxExpectations} characters.`;
  }
  const start = Date.parse(form.start);
  const end = Date.parse(form.end);
  if (Number.isNaN(start)) errors.start = 'Pick the scheduled start.';
  if (Number.isNaN(end)) errors.end = 'Pick the scheduled end.';
  if (!errors.start && !errors.end) {
    if (end <= start) errors.end = 'The end must be after the start.';
    else if (form.start.slice(0, 10) !== form.end.slice(0, 10)) errors.end = 'The end must be on the same day as the start.';
    else if ((end - start) / 60000 > maxSpanMin) errors.end = `The end must be at most ${formatMinutes(maxSpanMin)} after the start.`;
  }
  if (form.topics.length === 0) errors.topics = 'Add at least one topic.';
  else if (form.topics.length > maxTopics) errors.topics = `At most ${maxTopics} topics.`;
  const rows = form.topics.map((t) => {
    const row = {};
    if (!t.name.trim()) row.name = 'Name the topic.';
    if (t.scope.trim().length > maxScope) row.scope = `At most ${maxScope} characters.`;
    return row;
  });
  if (rows.some((r) => r.name || r.scope)) errors.rows = rows;
  if (!form.consent) errors.consent = 'Tick this to continue.';
  return { valid: Object.keys(errors).length === 0, errors };
}

/**
 * A WARNING (never an error: the form still submits) for a topic name of
 * fewer than `minWords` words. "Inertia" alone gives the report little to
 * match against what was said; "Newton's first law" gives it more.
 * Empty names get the error from validateLecture instead, so no warning.
 * @returns {string|null}
 */
export function topicNameWarning(name, minWords) {
  const words = name.trim().split(/\s+/).filter(Boolean).length;
  if (words === 0 || words >= minWords) return null;
  return `Under ${minWords} words. Name it the way you would say it in class.`;
}

/** The request body. Times have no offset: the server reads them in its own
 *  time zone ([llm] timezone), which is what the teacher typed them in.
 *  purpose is always "classroom": the only kind of session there is today. */
export function toPayload(form) {
  return {
    title: form.title.trim(),
    subject: form.subject.trim(),
    purpose: 'classroom',
    audience: form.audience.trim(),
    expectations: form.expectations.trim(),
    report_language: form.reportLanguage, // 'en' | 'hi' (contracts.md section 5)
    scheduled_start: form.start,
    scheduled_end: form.end,
    topics: form.topics.map((t) => ({ name: t.name.trim(), scope_note: t.scope.trim() })),
  };
}

/** One line under the Create button: how many problems, and which. Row
 *  numbers are as shown in the form (01, 02, ...). Empty when valid. */
export function errorSummary(errors) {
  const where = [];
  for (const field of ['title', 'subject', 'audience', 'expectations', 'start', 'end']) {
    if (errors[field]) where.push(field);
  }
  if (errors.topics) where.push('topics');
  (errors.rows ?? []).forEach((r, i) => {
    const n = String(i + 1).padStart(2, '0');
    if (r.name) where.push(`topic ${n} name`);
    if (r.scope) where.push(`topic ${n} scope`);
  });
  if (errors.consent) where.push('consent');
  if (where.length === 0) return '';
  return `${where.length} ${where.length === 1 ? 'thing' : 'things'} to fix: ${where.join(', ')}`;
}
