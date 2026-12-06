/* global process */
/**
 * expectationPoints.test.js -- splitExpectations (expectationPoints.js) on
 * numbered text, "1)" style, plain text and empty text.
 * Run with:  node frontend/src/lecture/expectationPoints.test.js
 */

import { splitExpectations } from './expectationPoints.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// --- numbered with "1." ---
let r = splitExpectations('1. Define a stack. 2. Trace push and pop. 3. Name two uses.');
assert('"1." on one line: numbered', r.numbered === true);
assert('"1." on one line: three points, markers removed',
  same(r.points, ['Define a stack.', 'Trace push and pop.', 'Name two uses.']));

r = splitExpectations('  1. First point\n2. Second point\n\n3. Third point  ');
assert('"1." on separate lines, extra spaces: three trimmed points',
  r.numbered && same(r.points, ['First point', 'Second point', 'Third point']));

r = splitExpectations('1. Cover arrays in about 2.5 hours. 2. Cover lists.');
assert('a decimal inside a point does not split it',
  same(r.points, ['Cover arrays in about 2.5 hours.', 'Cover lists.']));

r = splitExpectations('1. Intro 2. Body 4. Not next 3. End');
assert('a number out of order stays text',
  same(r.points, ['Intro', 'Body 4. Not next', 'End']));

r = splitExpectations('1. a 2. b 3. c 4. d 5. e 6. f 7. g 8. h 9. i 10. j 11. k');
assert('two-digit markers count', r.points.length === 11 && r.points[10] === 'k');

r = splitExpectations('Expectations for the course\n\n1. Atoms and molecules.\n2. The mole concept.');
assert('a heading line before "1.": numbered', r.numbered === true);
assert('the heading is kept as intro', r.intro === 'Expectations for the course');
assert('the heading is not a point', same(r.points, ['Atoms and molecules.', 'The mole concept.']));
assert('no heading: empty intro', splitExpectations('1. a 2. b').intro === '');

// --- numbered with "1)" ---
r = splitExpectations('1) Explain recursion\n2) Write a base case');
assert('"1)" style: numbered', r.numbered === true);
assert('"1)" style: two points', same(r.points, ['Explain recursion', 'Write a base case']));

// --- plain text ---
r = splitExpectations('Students can explain what a stack is and trace push and pop.');
assert('plain text: not numbered', r.numbered === false);
assert('plain text: one point, the whole text', r.points.length === 1 && r.points[0].startsWith('Students'));

r = splitExpectations('Covers chapter 1. Then 2. exercises');
assert('numbers mid-sentence (not at the start): plain', r.numbered === false);

r = splitExpectations('1. Only one point here.');
assert('a single "1." is plain: one point is not a list', r.numbered === false && r.points.length === 1);
assert('plain text: empty intro', r.intro === '');

// --- empty ---
assert('empty string: no points', same(splitExpectations(''), { numbered: false, intro: '', points: [] }));
assert('only spaces: no points', same(splitExpectations('   \n '), { numbered: false, intro: '', points: [] }));
assert('null: no points', same(splitExpectations(null), { numbered: false, intro: '', points: [] }));

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
