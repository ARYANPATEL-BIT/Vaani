/**
 * interviewApi.js -- the calls the interview page makes
 * (backend/vaani/interviews/api.py; routes in docs/contracts.md section 7,
 * INTERVIEW API v0.1).
 *
 * Same origin and the same answer shape as lectureApi.js ({ status, body,
 * error }, never throws): it is the same `call`. fetchFn: tests pass a fake.
 */

import { call } from '../lecture/lectureApi.js';

const ROOT = '/api/interviews';
const one = (id) => `${ROOT}/${encodeURIComponent(id)}`;
const get = { method: 'GET' };
const post = { method: 'POST' };

/** My lectures, each with selectable / reason / taught_concepts. */
export const listPickable = ({ fetchFn } = {}) => call(`${ROOT}/lectures`, get, fetchFn);
/** 202 { id, state: "planning" }: the questions are planned in the background. */
export const createInterview = (payload, { fetchFn } = {}) => call(ROOT, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(payload),
}, fetchFn);
/** My interviews, newest first (one list: the route has no paging). */
export const listInterviews = ({ fetchFn } = {}) => call(ROOT, get, fetchFn);
export const getInterview = (id, { fetchFn } = {}) => call(one(id), get, fetchFn);
/** planned or live -> scoring. */
export const endInterview = (id, { fetchFn } = {}) => call(`${one(id)}/end`, post, fetchFn);
/** score_failed -> scoring. */
export const scoreAgain = (id, { fetchFn } = {}) => call(`${one(id)}/score`, post, fetchFn);
export const getReport = (id, { fetchFn } = {}) => call(`${one(id)}/report`, get, fetchFn);
/** The report as Markdown, built by the server. A plain link downloads it
 *  (the server answers with Content-Disposition: attachment). */
export const reportMarkdownUrl = (id) => `${one(id)}/report.md`;
