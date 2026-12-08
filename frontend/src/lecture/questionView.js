/**
 * questionView.js -- one topic's interview questions (LECTURE API v0.8,
 * report notes.detailed[*].questions) as ReportQuestions.jsx draws them,
 * and the "show answer outline" toggle's state.
 *
 * Pure: no React, so node tests it (questionView.test.js). The server has
 * already checked, ordered and capped the questions (backend
 * lectures/questions.py); this file only splits them into the two lists
 * that are never mixed, "taught" and "beyond", and groups each list by
 * concept, keeping the server's order (basic to scenario).
 *
 * A report from before v0.8 has no `questions` field: both lists are empty
 * and the page draws nothing for them.
 */

export const LEVEL_LABEL = {
  basic: 'Basic',
  intermediate: 'Intermediate',
  advanced: 'Advanced',
  scenario: 'Scenario',
};
export const SCOPE_LABEL = { taught: 'Taught', beyond: 'Beyond' };
export const SCOPE_TITLE = {
  taught: 'Taught in class',
  beyond: 'Beyond this class: general knowledge, not from the lecture',
};

/** `questions` (the report's list, or undefined) to
 *  { taught: [{ concept, items }], beyond: [{ concept, items }] }.
 *  Each item has a `key` that is stable for the page's life: the topic
 *  index and the question's position in the report. */
export function questionsOf(topicIdx, questions = []) {
  const items = questions.map((q, i) => ({
    key: `${topicIdx}-${i}`,
    scope: q.scope,
    level: LEVEL_LABEL[q.level] ?? q.level,
    question: q.question,
    keyPoints: q.key_points,
  }));
  return {
    taught: byConcept(items, questions, 'taught'),
    beyond: byConcept(items, questions, 'beyond'),
  };
}

function byConcept(items, questions, scope) {
  const groups = new Map(); // a Map keeps the order concepts first appear in
  items.forEach((item, i) => {
    if (item.scope !== scope) return;
    const concept = questions[i].concept;
    if (!groups.has(concept)) groups.set(concept, []);
    groups.get(concept).push(item);
  });
  return [...groups].map(([concept, list]) => ({ concept, items: list }));
}

/** The open outlines after one press on `key`: a NEW Set (React only
 *  redraws when the state is a new object, never when one is changed). */
export function toggleOutline(open, key) {
  const next = new Set(open);
  if (next.has(key)) next.delete(key);
  else next.add(key);
  return next;
}

/** Is this question's outline shown? Always on paper (the print view has
 *  no buttons to press); on screen only once the student asked for it. */
export function outlineShown(open, key, print) {
  return print || open.has(key);
}
