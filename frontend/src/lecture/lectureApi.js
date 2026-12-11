/**
 * lectureApi.js -- the calls to lecture mode (backend/vaani/lectures/api.py;
 * routes in docs/contracts.md section 5).
 *
 * Relative paths: Vite forwards /api to the backend (vite.config.js), so the
 * page and the API are ONE origin and the vaani_session cookie goes along.
 *
 * Every call resolves to { status, body, error } and never throws:
 *   status  the HTTP status, or null when no answer came;
 *   body    the parsed JSON (null when there is none);
 *   error   a plain sentence for the user, or null on success.
 * The backend's refusals ({ type: "error", code, message }) are written for
 * the user and are shown, unless they carry raw detail (plainError.js); a
 * server failure (5xx) never shows its text. The raw answer goes to
 * console.debug. Lecture, history and interview calls all use this `call`.
 * fetchFn: tests pass a fake fetch.
 */

import { logRaw, looksTechnical } from '../api/plainError.js';

export const OFFLINE = "Vaani couldn't be reached. Check your connection, then try again.";
export const TEMPORARY = "That didn't work right now. This is usually temporary: try again in a moment.";
export const FORM_REJECTED = "Part of the form wasn't accepted. Check the fields, then try again.";
// Refusals whose server text carries raw detail (an exception, a route).
const PLAIN_BY_CODE = {
  LECTURE_BAD_AUDIO: "This file couldn't be read as a recording. Try another audio file.",
  INTERVIEW_SCORE_FAILED: "Your answers couldn't be scored. Press Score again to retry.",
};

export function describe(status, body) {
  logRaw(`request failed (${status ?? 'no answer'})`, body);
  if (status === null) return OFFLINE;
  if (status >= 500) return TEMPORARY;
  if (PLAIN_BY_CODE[body?.code]) return PLAIN_BY_CODE[body.code];
  // FastAPI's own validation answer: { detail: [{ loc, msg }] }
  if (status === 422 && Array.isArray(body?.detail)) return FORM_REJECTED;
  const text = body?.message;
  return typeof text === 'string' && text.trim() && !looksTechnical(text) ? text.trim() : TEMPORARY;
}

export async function call(path, options, fetchFn = fetch) {
  let res;
  try {
    res = await fetchFn(path, options);
  } catch (err) {
    logRaw('request failed (no answer)', err);
    return { status: null, body: null, error: OFFLINE };
  }
  const body = await res.json().catch(() => null);
  // Every route answers JSON; a 200 without it is a page, not the API.
  if (res.ok && body === null) return { status: res.status, body: null, error: OFFLINE };
  return { status: res.status, body, error: res.ok ? null : describe(res.status, body) };
}

const base = (id) => `/api/lectures/${encodeURIComponent(id)}`;
const json = (data) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
});

export const listLectures = ({ fetchFn } = {}) => call('/api/lectures', { method: 'GET' }, fetchFn);
export const createLecture = (payload, { fetchFn } = {}) => call('/api/lectures', json(payload), fetchFn);
export const getLecture = (id, { fetchFn } = {}) => call(base(id), { method: 'GET' }, fetchFn);
export const getTranscript = (id, { fetchFn } = {}) => call(`${base(id)}/transcript`, { method: 'GET' }, fetchFn);
/** Finish. `completion` (optional, LECTURE API v0.9): the upload form's
 *  answer, { completed_topics: [...] }; left out, the server waits for
 *  answerCompletion (or its own timeout). */
export const finishLecture = (id, { completion, fetchFn } = {}) => call(
  `${base(id)}/finish`, completion ? json(completion) : { method: 'POST' }, fetchFn,
);
/** After a live recording: { completed_topics: [...] } or { skip: true }. */
export const answerCompletion = (id, body, { fetchFn } = {}) => call(`${base(id)}/completion`, json(body), fetchFn);
export const deleteLecture = (id, { fetchFn } = {}) => call(base(id), { method: 'DELETE' }, fetchFn);
/** The report as Markdown, built by the server in code. A plain link to it
 *  downloads it: the server answers with Content-Disposition: attachment. */
export const summaryUrl = (id) => `${base(id)}/summary.md`;

/** One chunk: a COMPLETE audio file as the raw body (not multipart). */
export function postChunk(id, { seq, offsetMs, blob, recordingStartedAt }, { fetchFn } = {}) {
  const query = new URLSearchParams({ seq: String(seq), offset_ms: String(Math.round(offsetMs)) });
  if (recordingStartedAt) query.set('recording_started_at', recordingStartedAt);
  return call(`${base(id)}/chunks?${query}`, { method: 'POST', body: blob }, fetchFn);
}

/**
 * The whole recording as the raw body. fetch() cannot report how much of a
 * request body has been sent, so this one call uses XMLHttpRequest, whose
 * upload.onprogress does. `xhr` is injectable for tests.
 * recordingStartedAt (optional): when the recording began, as the form's
 * "2026-12-04T10:05" (no offset: the server reads it in its own time zone,
 * like scheduled_start). With it the report can say "On time" or "Late by".
 */
export function uploadRecording(id, file, { onProgress, recordingStartedAt, xhr = new XMLHttpRequest() } = {}) {
  const query = recordingStartedAt ? `?${new URLSearchParams({ recording_started_at: recordingStartedAt })}` : '';
  return new Promise((resolve) => {
    xhr.open('POST', `${base(id)}/upload${query}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress?.(e.loaded / e.total);
    };
    xhr.onerror = () => resolve({ status: null, body: null, error: OFFLINE });
    xhr.onload = () => {
      let body = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      const ok = xhr.status >= 200 && xhr.status < 300;
      resolve({ status: xhr.status, body, error: ok ? null : describe(xhr.status, body) });
    };
    xhr.send(file);
  });
}
