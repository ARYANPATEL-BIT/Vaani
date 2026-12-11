/* global process */
/**
 * landingVars.test.js -- the landing page's Paper / Ink palettes
 * (landingVars.js: PALETTE from landingContent.js, PALETTE_INK its own).
 *
 * Covers:
 * 1. Paper: the page is paper with ink text, and the always-dark pieces'
 *    pair (--lp-band-*) equals paper and ink, so the reset in landing.css
 *    changes nothing in paper mode.
 * 2. Ink: the page swaps to a dark paper and light text, while the band
 *    pair stays light-on-dark (the tape, nav and ink bands keep their look).
 * 3. Both palettes give the same set of variables, so no variable is left
 *    undefined when the theme flips.
 *
 * Run with:
 *   node frontend/src/landing/landingVars.test.js
 */

import { landingVars } from './landingVars.js';

let passed = 0;
let failed = 0;

function assert(description, condition) {
  if (condition) {
    passed += 1;
    console.log(`  ok   ${description}`);
  } else {
    failed += 1;
    console.error(`  FAIL ${description}`);
  }
}

console.log('1. paper');
const paper = landingVars(false);
assert('page is paper', paper['--lp-paper'] === '#EEE9DF');
assert('text is ink', paper['--lp-ink'] === '#141312');
assert('band pair equals paper and ink', paper['--lp-band-paper'] === paper['--lp-paper'] && paper['--lp-band-ink'] === paper['--lp-ink']);
assert('camelCase becomes kebab-case', paper['--lp-paper-deep'] === '#E4DDD0');
// The cut band's text over the portrait uses these: equal to the normal
// muted and red text in paper mode, so paper mode looks exactly as before.
assert('band muted equals muted on paper', paper['--lp-band-muted'] === paper['--lp-muted']);
assert('band red text equals red text on paper', paper['--lp-band-red-text'] === paper['--lp-red-text']);

console.log('2. ink');
const ink = landingVars(true);
assert('page turns dark', ink['--lp-paper'] === '#141312');
assert('text turns light', ink['--lp-ink'] === '#EEE9DF');
assert('band keeps light text', ink['--lp-band-paper'] === '#EEE9DF');
assert('band stays dark, a shade under the page', ink['--lp-band-ink'] === '#0B0A09');
assert('red text uses the bright red on a dark page', ink['--lp-red-text'] === '#FF3B1C');
assert('band muted stays the paper muted in ink mode', ink['--lp-band-muted'] === paper['--lp-muted']);
assert('band red text stays the deep red in ink mode', ink['--lp-band-red-text'] === paper['--lp-red-text']);

console.log('3. same variables in both');
const keys = (o) => Object.keys(o).sort().join(',');
assert('identical key sets', keys(paper) === keys(ink));
assert('timings are kept', ink['--lp-letter-step'] === paper['--lp-letter-step']);

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
