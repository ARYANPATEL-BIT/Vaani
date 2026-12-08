/* global process */
/**
 * questionView.test.js -- interview questions on the report page, on the
 * REAL module. No server, no browser, no React. Run with:
 *   node frontend/src/lecture/questionView.test.js
 *
 * Covers: the taught / beyond split grouped by concept in the server's
 * order, labels, an old report without questions, and the "show answer
 * outline" toggle (pure functions; ReportQuestions.jsx only calls them).
 */

import { LEVEL_LABEL, outlineShown, questionsOf, toggleOutline } from './questionView.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

const q = (concept, level, scope, question, points = ['a', 'b']) => ({
  concept, level, scope, question, key_points: points, segment_ids: scope === 'taught' ? [1] : [], ai_generated: true,
});
// The server's order: taught (basic to scenario), then beyond.
const report = [
  q('inertia', 'basic', 'taught', 'What is inertia?'),
  q('friction', 'basic', 'taught', 'What slows the ball?'),
  q('inertia', 'scenario', 'taught', 'A bus stops: what happens?'),
  q('mass', 'advanced', 'beyond', 'How is mass measured?', ['x', 'y', 'z']),
];

// --- grouping ---
const v = questionsOf(2, report);
assert('taught grouped by concept, in first-seen order',
  v.taught.map((g) => g.concept).join() === 'inertia,friction');
assert('a concept keeps the server order inside it (basic before scenario)',
  v.taught[0].items.map((i) => i.question).join('|') === 'What is inertia?|A bus stops: what happens?');
assert('beyond is its own list, never mixed into taught',
  v.beyond.length === 1 && v.beyond[0].concept === 'mass'
  && !v.taught.some((g) => g.items.some((i) => i.scope === 'beyond')));
assert('level label and key points carried', v.beyond[0].items[0].level === 'Advanced'
  && v.beyond[0].items[0].keyPoints.length === 3 && LEVEL_LABEL.scenario === 'Scenario');
assert('keys are unique and name the topic', new Set([...v.taught, ...v.beyond]
  .flatMap((g) => g.items.map((i) => i.key))).size === 4 && v.taught[0].items[0].key === '2-0');

// --- an old report (before LECTURE API v0.8) ---
const old = questionsOf(0, undefined);
assert('no questions field: two empty lists, no error', old.taught.length === 0 && old.beyond.length === 0);

// --- the toggle ---
const none = new Set();
assert('outline hidden at first', !outlineShown(none, '2-0', false));
const one = toggleOutline(none, '2-0');
assert('a press shows that outline only', outlineShown(one, '2-0', false) && !outlineShown(one, '2-1', false));
assert('the toggle returns a new Set (React redraws) and leaves the old one', one !== none && none.size === 0);
assert('a second press hides it again', !outlineShown(toggleOutline(one, '2-0'), '2-0', false));
assert('print shows every outline, pressed or not', outlineShown(none, '2-1', true));

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
