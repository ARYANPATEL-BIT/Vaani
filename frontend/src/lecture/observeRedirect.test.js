/* global process */
/**
 * observeRedirect.test.js -- old /lecture links land on /observe
 * (observeRedirect.js).
 *
 * Covers:
 * 1. The bare page: /lecture goes to /observe.
 * 2. The screen in the query is kept: ?new=1 and ?id=<id>.
 * 3. A #fragment is kept, and the host is dropped (a path, not a full URL,
 *    so the redirect can never leave this site).
 *
 * Run with:
 *   node frontend/src/lecture/observeRedirect.test.js
 */

import { observeRedirect } from './observeRedirect.js';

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

const TO = '/observe';
const at = (path) => observeRedirect(`http://localhost:5173${path}`, TO);

console.log('1. the bare page');
assert('/lecture -> /observe', at('/lecture') === '/observe');

console.log('2. the screen in the query is kept');
assert('?new=1 kept', at('/lecture?new=1') === '/observe?new=1');
assert('?id=<id> kept', at('/lecture?id=abc-123') === '/observe?id=abc-123');
assert('several params kept in order', at('/lecture?id=7&x=1') === '/observe?id=7&x=1');

console.log('3. fragment kept, host dropped');
assert('#fragment kept', at('/lecture?id=7#report') === '/observe?id=7#report');
assert('result is a path on this site', observeRedirect('https://evil.example/lecture?id=1', TO) === '/observe?id=1');

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
