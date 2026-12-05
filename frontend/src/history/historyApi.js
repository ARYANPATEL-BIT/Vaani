/**
 * historyApi.js -- the calls the history page makes (backend/vaani/history.py;
 * routes in docs/contracts.md section 6). Lectures are opened and deleted
 * through the lecture routes (lecture/lectureApi.js).
 *
 * Same origin and the same answer shape as lectureApi.js ({ status, body,
 * error }, never throws): it is the same `call`. fetchFn: tests pass a fake.
 */

import { call } from '../lecture/lectureApi.js';

const conv = (id) => `/api/history/conversations/${encodeURIComponent(id)}`;

/** One page of `kind` ("conversations" or "lectures"), from `offset`. */
export function listHistory(kind, offset = 0, { fetchFn } = {}) {
  const query = new URLSearchParams({ kind, offset: String(offset) });
  return call(`/api/history?${query}`, { method: 'GET' }, fetchFn);
}

export const getConversation = (id, { fetchFn } = {}) => call(conv(id), { method: 'GET' }, fetchFn);
export const deleteConversation = (id, { fetchFn } = {}) => call(conv(id), { method: 'DELETE' }, fetchFn);
