/* global process */
/**
 * tapeLabel.test.js -- fitLabelText (tapeLabel.js): short, long and very
 * long text, the title's and the meta's limits, and nothing measured yet.
 * Run with:  node frontend/src/lecture/tapeLabel.test.js
 */

import { fitLabelText } from './tapeLabel.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// The title on a 348 px label: 68% is 236 px, 21 down to 11 px.
const TITLE = { boxWidth: 236, maxSize: 21, minSize: 11 };
// The meta on the same label: same width, 11 down to 9 px.
const META = { boxWidth: 236, maxSize: 11, minSize: 9 };

assert('short title: start size', fitLabelText({ ...TITLE, textWidth: 120 }) === 21);
assert('title exactly as wide as the box: start size', fitLabelText({ ...TITLE, textWidth: 236 }) === 21);
assert('title 1.5 times the box: 14 px', fitLabelText({ ...TITLE, textWidth: 354 }) === 14);
assert('shrinks to a whole size that still fits (never rounds up)',
  fitLabelText({ ...TITLE, textWidth: 360 }) === 13);
assert('exactly fits at 11 px: 11', fitLabelText({ ...TITLE, textWidth: 236 * 21 / 11 }) === 11);
assert('too long even at 11 px: stays at 11 (CSS adds the "...")',
  fitLabelText({ ...TITLE, textWidth: 900 }) === 11);

assert('meta that fits: 11 px', fitLabelText({ ...META, textWidth: 200 }) === 11);
assert('meta a little long: 10 px', fitLabelText({ ...META, textWidth: 255 }) === 10);
assert('meta far too long: 9 px (CSS adds the "...")', fitLabelText({ ...META, textWidth: 900 }) === 9);

assert('nothing measured yet (text width 0): start size', fitLabelText({ ...TITLE, textWidth: 0 }) === 21);
assert('box not laid out yet (width 0): start size',
  fitLabelText({ ...TITLE, boxWidth: 0, textWidth: 300 }) === 21);

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
