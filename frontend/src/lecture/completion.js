/**
 * completion.js -- "Which topics did you complete?" (LECTURE API v0.9,
 * docs/contracts.md section 5): the checklist's state, the request it
 * sends, the countdown while the server waits, and how the report shows
 * the answer.
 *
 * Pure: no React, so node tests it (completion.test.js). The SERVER keeps
 * the deadline (finished_at + [lecture].completion_wait_s) and runs the
 * analysis when it passes; the page only counts down to the `deadline` the
 * server sent, so there is no wait time written here.
 *
 * The answer, stored per topic: true completed, false continues next class.
 */

/** The checklist at first: every topic unticked (not completed). */
export function emptyChoice(topics) {
  return topics.map(() => false);
}

/** One tick: a NEW array (React redraws only for a new value). */
export function toggleTopic(choice, idx) {
  return choice.map((on, i) => (i === idx ? !on : on));
}

/** The request body: the indexes of the ticked topics (may be empty). */
export function completionBody(choice) {
  return { completed_topics: choice.flatMap((on, i) => (on ? [i] : [])) };
}

/** Whole seconds until `deadline` (ISO 8601), never below 0. */
export function secondsLeft(deadline, nowMs) {
  return Math.max(0, Math.ceil((Date.parse(deadline) - nowMs) / 1000));
}

/** 299 -> "4:59". */
export function formatLeft(seconds) {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

/** Is the lecture waiting for the answer? (GET /api/lectures/{id}). */
export function isWaiting(lecture) {
  return lecture?.completion?.state === 'waiting';
}

// How the answer came, in the report (completion.py's states).
export const SOURCE_TEXT = {
  teacher: "The teacher's answer.",
  skipped: 'The teacher skipped the question: every topic continues next class.',
  timeout: 'No answer in time: every topic continues next class.',
};

/** A topic's tag: "Completed" or "Continues next class". */
export function stateLabel(completed) {
  return completed ? 'Completed' : 'Continues next class';
}

/** The report's `completion` as the page shows it; null for a report from
 *  before v0.9 (nothing is drawn). */
export function completionOf(c) {
  if (!c) return null;
  return {
    source: SOURCE_TEXT[c.source] ?? c.source,
    topics: c.topics.map((t) => ({
      key: t.idx,
      name: t.name,
      discovered: t.discovered,
      completed: t.completed,
      label: stateLabel(t.completed),
    })),
  };
}
