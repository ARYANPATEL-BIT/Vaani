/* global process */
/**
 * lectureIntro.test.js -- the two pure parts of the first-visit intro, on
 * the REAL modules: when it plays (introDecision.js) and how "seen" is kept
 * (introSeen.js). No browser: storage is a small fake.
 * Run with:  node frontend/src/lecture/lectureIntro.test.js
 */

import { shouldPlayIntro } from './introDecision.js';
import { hasSeenIntro, introKey, markIntroSeen } from './introSeen.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// --- shouldPlayIntro ---
const fresh = { signedIn: true, search: '', seen: false, reducedMotion: false };
assert('a new user on the list: play', shouldPlayIntro(fresh) === 'play');
assert('"?" alone is still the list', shouldPlayIntro({ ...fresh, search: '?' }) === 'play');
assert('not signed in: none', shouldPlayIntro({ ...fresh, signedIn: false }) === 'none');
assert('a direct link to a lecture: none', shouldPlayIntro({ ...fresh, search: '?id=abc' }) === 'none');
assert('the new-lecture form: none', shouldPlayIntro({ ...fresh, search: '?new=1' }) === 'none');
assert('query without "?" works too', shouldPlayIntro({ ...fresh, search: 'id=abc' }) === 'none');
assert('an unrelated query still plays', shouldPlayIntro({ ...fresh, search: '?utm=x' }) === 'play');
assert('already seen: none', shouldPlayIntro({ ...fresh, seen: true }) === 'none');
assert('reduced motion: fade', shouldPlayIntro({ ...fresh, reducedMotion: true }) === 'fade');
assert('reduced motion but seen: none', shouldPlayIntro({ ...fresh, seen: true, reducedMotion: true }) === 'none');
assert('reduced motion on a lecture link: none',
  shouldPlayIntro({ ...fresh, search: '?id=1', reducedMotion: true }) === 'none');

// --- introSeen ---
function fakeStorage() {
  const data = new Map();
  return { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)), data };
}
const broken = () => { throw new Error('site data blocked'); };

const a = { email: 'a@example.com', name: 'A' };
const b = { email: 'b@example.com', name: 'B' };
const nobody = { email: null, name: null };

assert('one key per user', introKey(a) === 'vaani.lectureIntroSeen.a@example.com');
assert('no email: the "local" key', introKey(nobody) === 'vaani.lectureIntroSeen.local');
assert('no user at all: the "local" key', introKey(undefined) === 'vaani.lectureIntroSeen.local');

const store = fakeStorage();
assert('a new user has not seen it', hasSeenIntro(a, () => store) === false);
markIntroSeen(a, () => store);
assert('after marking, the user has seen it', hasSeenIntro(a, () => store) === true);
assert('another user on the same browser has not', hasSeenIntro(b, () => store) === false);
assert('the auth-off user has not', hasSeenIntro(nobody, () => store) === false);
assert('exactly one key was written', store.data.size === 1);

const junk = fakeStorage();
junk.setItem(introKey(a), 'yes');
assert('a value that is not "1" is not seen', hasSeenIntro(a, () => junk) === false);

assert('storage that throws on read counts as seen', hasSeenIntro(a, broken) === true);
let threw = false;
try { markIntroSeen(a, broken); } catch { threw = true; }
assert('storage that throws on write does not throw', threw === false);

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
