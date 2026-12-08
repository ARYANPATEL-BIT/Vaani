/* global process */
/**
 * transcriptPref.test.js -- the report's transcript switch (transcriptPref.js):
 * the default by window width, and the stored choice per user. No browser:
 * storage is a small fake.
 * Run with:  node frontend/src/lecture/transcriptPref.test.js
 */

import {
  defaultTranscriptOn, openingReport, readTranscriptOn, saveTranscriptOn, transcriptKey,
} from './transcriptPref.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}
function fakeStorage() {
  const data = new Map();
  return { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)), data };
}
const broken = () => { throw new Error('site data blocked'); };

const P = 'test.transcript.';
const opts = { prefix: P, minWidth: 1200 };
const a = { email: 'a@example.com', name: 'A' };
const b = { email: 'b@example.com', name: 'B' };

// --- the default ---
assert('1440 px: on', defaultTranscriptOn(1440, 1200) === true);
assert('exactly 1200 px: on', defaultTranscriptOn(1200, 1200) === true);
assert('1199 px: off', defaultTranscriptOn(1199, 1200) === false);
assert('390 px: off', defaultTranscriptOn(390, 1200) === false);

// --- the key ---
assert('one key per user', transcriptKey(a, P) === 'test.transcript.a@example.com');
assert('no email: the "local" key', transcriptKey({ email: null }, P) === 'test.transcript.local');
assert('no user: the "local" key', transcriptKey(undefined, P) === 'test.transcript.local');

// --- stored value ---
const store = fakeStorage();
assert('nothing stored, wide: default on', readTranscriptOn(a, 1440, opts, () => store) === true);
assert('nothing stored, narrow: default off', readTranscriptOn(a, 390, opts, () => store) === false);
saveTranscriptOn(a, false, P, () => store);
assert('stored off wins on a wide window', readTranscriptOn(a, 1440, opts, () => store) === false);
saveTranscriptOn(a, true, P, () => store);
assert('stored on wins on a narrow window', readTranscriptOn(a, 390, opts, () => store) === true);
assert('another user keeps the default', readTranscriptOn(b, 390, opts, () => store) === false);
assert('one key was written', store.data.size === 1 && store.data.get(P + a.email) === '1');

const junk = fakeStorage();
junk.setItem(transcriptKey(a, P), 'yes');
assert('a value that is not "1" or "0": the default', readTranscriptOn(a, 390, opts, () => junk) === false);

assert('storage that throws on read: the default', readTranscriptOn(a, 1440, opts, broken) === true);
let threw = false;
try { saveTranscriptOn(a, true, P, broken); } catch { threw = true; }
assert('storage that throws on write does not throw', threw === false);

// --- opening the report from an interview link (?seg=<id>) ---
assert('no ?seg: the saved choice, nothing marked',
  openingReport(null, false).on === false && openingReport(null, false).highlight === null
  && openingReport(null, true).on === true);
const linked = openingReport('41', false);
assert('?seg=41: the column shown and line 41 marked (a number, as segment ids are)',
  linked.on === true && linked.highlight.id === 41 && linked.highlight.n === 1);
assert('?seg that is not a whole number: as if there were none',
  ['', 'abc', '4.5', '-3', '12x'].every((s) => openingReport(s, false).on === false && openingReport(s, false).highlight === null));
{
  // Opening with ?seg must not save anything: only the button saves.
  const store = fakeStorage();
  const saved = readTranscriptOn(a, 800, opts, () => store);
  const open = openingReport('7', saved);
  assert('?seg leaves the stored choice untouched', open.on === true && store.data.size === 0
    && readTranscriptOn(a, 800, opts, () => store) === false);
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
