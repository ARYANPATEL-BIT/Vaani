/**
 * setup.js -- the setup screen's rules, as pure functions (no React, no
 * config.js), so node tests them (setup.test.js). SetupScreen.jsx only
 * calls these. The limits come in as an argument ({ maxLectures,
 * minQuestions, maxQuestions }, from config.js through the caller): they
 * mirror the server's [interview] settings, and the server checks again.
 *
 *   pickerRows      GET /api/interviews/lectures -> one row per lecture,
 *                   greyed out with the server's reason when not selectable
 *   noneSelectable  the list has lectures but not one can be picked (then
 *                   the page says why above the list)
 *   toggleLecture   tick or untick one lecture, refusing a pick over the limit
 *   keepSelectable  after the list is read again: drop picks that can no
 *                   longer be picked (or are gone)
 *   checkSettings   the settings form's problems, one sentence per field
 *   createPayload   the POST /api/interviews body
 */

import { DIFFICULTIES, INPUTS, LANGUAGES } from './interviewContent.js';

/** "6 Dec 2026", in the browser's own time zone. */
export function formatDay(iso) {
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function pickerRows(lectures) {
  return lectures.map((l, i) => ({
    id: l.id,
    no: String(i + 1).padStart(2, '0'),
    title: l.title,
    subject: l.subject,
    date: formatDay(l.created_at),
    concepts: l.selectable
      ? `${l.taught_concepts} ${l.taught_concepts === 1 ? 'concept' : 'concepts'}`
      : null,
    count: l.selectable ? l.taught_concepts : 0, // the clipboard's sums (clipboard.js coverage)
    selectable: Boolean(l.selectable),
    // The server's own words ("needs re-analysis", "analysis failed", ...).
    reason: l.selectable ? null : l.reason,
  }));
}

/** True when there are rows and every one is greyed out. An empty list is
 *  false: it has its own sentence ("No lectures yet..."). */
export function noneSelectable(rows) {
  return rows.length > 0 && rows.every((r) => !r.selectable);
}

/**
 * Tick or untick `id`. Returns { selected, message }: the new list (a new
 * array, the old one is never changed) and a short sentence when the pick
 * was refused, else null. A lecture that is not selectable never changes.
 */
export function toggleLecture(selected, row, { maxLectures }) {
  if (!row.selectable) return { selected, message: null };
  if (selected.includes(row.id)) return { selected: selected.filter((x) => x !== row.id), message: null };
  if (selected.length >= maxLectures) {
    return { selected, message: `You can pick up to ${maxLectures} lectures. Untick one to pick another.` };
  }
  return { selected: [...selected, row.id], message: null };
}

/** `selected` without the ids that are no longer selectable rows. Returns
 *  the same array when nothing was dropped (so React sees no change). */
export function keepSelectable(selected, rows) {
  const kept = selected.filter((id) => rows.some((r) => r.id === id && r.selectable));
  return kept.length === selected.length ? selected : kept;
}

const ids = (list) => list.map((o) => o.id);

/**
 * The form's problems as { field: sentence }; an empty object means it can
 * be sent. questionCount may be the input's text ("12") or a number.
 */
export function checkSettings({ lectureIds, questionCount, difficulty, answerLanguage, input }, { maxLectures, minQuestions, maxQuestions }) {
  const errors = {};
  if (lectureIds.length === 0) errors.lectures = 'Pick at least one lecture.';
  else if (lectureIds.length > maxLectures) errors.lectures = `At most ${maxLectures} lectures.`;
  const n = Number(questionCount);
  if (String(questionCount).trim() === '' || !Number.isInteger(n) || n < minQuestions || n > maxQuestions) {
    errors.questionCount = `Choose a whole number from ${minQuestions} to ${maxQuestions}.`;
  }
  if (!ids(DIFFICULTIES).includes(difficulty)) errors.difficulty = 'Choose a difficulty.';
  if (!ids(LANGUAGES).includes(answerLanguage)) errors.answerLanguage = 'Choose a language.';
  if (!ids(INPUTS).includes(input)) errors.input = 'Choose voice or text.';
  return errors;
}

export function createPayload({ lectureIds, questionCount, difficulty, answerLanguage, input, followUps }) {
  return {
    lecture_ids: [...lectureIds],
    question_count: Number(questionCount),
    difficulty,
    answer_language: answerLanguage,
    input,
    follow_ups: followUps,
  };
}
