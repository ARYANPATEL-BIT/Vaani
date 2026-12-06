/* global process */
/**
 * sign.test.js -- the pure parts of the Sign panel, on the REAL modules:
 * normalisation and k-nearest neighbours (handMath.js), the 1 s hold rule
 * (holdRule.js) and per-user storage (signStore.js). No camera, no browser.
 *
 * The hands are SYNTHETIC (fixtures/hands.js): shapes drawn point by point
 * in MediaPipe's layout, not recorded from a camera.
 *
 * Run with:  node frontend/src/sign/sign.test.js
 */

import { handDistance, nearestWord, normaliseHand } from './handMath.js';
import { createHoldRule } from './holdRule.js';
import { loadSigns, saveSigns, signsKey, toSamples, withWord, withoutWord } from './signStore.js';
import { placeHand } from './fixtures/hands.js';
import { flipTransform } from './zoom.js';
import { errorText, fileProblem } from './modelError.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}

// The values the app uses (config.js cannot be imported in Node: it reads
// import.meta.env). Keep in step with SIGN_K, SIGN_MAX_DISTANCE, SIGN_HOLD_MS.
const K = 5;
const LIMIT = 0.35;
const HOLD = 1000;

// --- normaliseHand ---
const here = normaliseHand(placeHand('vee', { cx: 0.3, cy: 0.8, size: 0.2 }));
const moved = normaliseHand(placeHand('vee', { cx: 0.7, cy: 0.6, size: 0.2 }));
const far = normaliseHand(placeHand('vee', { cx: 0.5, cy: 0.7, size: 0.08 }));
const wide = normaliseHand(placeHand('vee', { cx: 0.5, cy: 0.7, size: 0.15, aspect: 16 / 9 }), 16 / 9);
assert('63 numbers per hand', here.length === 63);
assert('the wrist is at the origin', here[0] === 0 && here[1] === 0 && here[2] === 0);
assert('the palm is 1 long', Math.abs(Math.hypot(here[27], here[28], here[29]) - 1) < 1e-9);
assert('moved in the picture: same numbers', handDistance(here, moved) < 1e-9);
assert('farther from the camera: same numbers', handDistance(here, far) < 1e-9);
assert('a 16:9 picture, with its aspect: same numbers', handDistance(here, wide) < 1e-9);
const wideNoAspect = normaliseHand(placeHand('vee', { cx: 0.5, cy: 0.7, size: 0.15, aspect: 16 / 9 }));
assert('a 16:9 picture WITHOUT its aspect differs (why the aspect is passed)', handDistance(here, wideNoAspect) > 0.05);
assert('a different shape is far away', handDistance(here, normaliseHand(placeHand('fist', { cx: 0.3, cy: 0.8, size: 0.2 }))) > LIMIT);
assert('wrong landmark count: null', normaliseHand([{ x: 0, y: 0, z: 0 }]) === null);
const flat = Array.from({ length: 21 }, () => ({ x: 0.5, y: 0.5, z: 0 }));
assert('a palm of zero size: null', normaliseHand(flat) === null);

// --- nearestWord (k = 5) ---
// Teach 5 jittered snapshots each of three words.
const snaps = (shape, seed0) => Array.from({ length: 5 }, (_, i) =>
  normaliseHand(placeHand(shape, { cx: 0.5, cy: 0.7, size: 0.2, jitter: 0.03, seed: seed0 + i })));
let signs = {};
signs = withWord(signs, 'hello', snaps('open', 10));
signs = withWord(signs, 'water', snaps('vee', 20));
signs = withWord(signs, 'yes', snaps('fist', 30));
const samples = toSamples(signs);
assert('15 samples from 3 words', samples.length === 15);
const seen = normaliseHand(placeHand('vee', { cx: 0.2, cy: 0.9, size: 0.1, jitter: 0.03, seed: 99 }));
const g = nearestWord(seen, samples, K);
assert('a V anywhere in the picture is "water"', g.word === 'water');
assert('all 5 nearest name it: confidence 1', g.confidence === 1);
assert('its distance is under the limit', g.distance < LIMIT);
// A 4-to-1 vote: four "a" snapshots and one "b" snapshot all close by.
const v0 = here;
const nudged = (d) => v0.map((n, i) => (i === 24 ? n + d : n));
const mixed = [
  { word: 'a', vec: nudged(0.01) }, { word: 'a', vec: nudged(0.02) }, { word: 'a', vec: nudged(0.03) },
  { word: 'a', vec: nudged(0.04) }, { word: 'b', vec: nudged(0.005) }, { word: 'b', vec: nudged(2) },
];
const vote = nearestWord(v0, mixed, K);
assert('4 of the 5 nearest say "a": "a" wins', vote.word === 'a');
assert('confidence is 4 / 5 = 0.8', vote.confidence === 0.8);
assert('the 6th sample (farther) does not vote', nearestWord(v0, mixed, K).confidence === 0.8);
assert('nothing taught: null', nearestWord(v0, [], K) === null);
const tie = nearestWord(v0, [{ word: 'x', vec: nudged(0.1) }, { word: 'y', vec: nudged(0.05) }], K);
assert('a 1-1 tie goes to the nearer word', tie.word === 'y' && tie.confidence === 0.5);
// "No match": only open and fist taught, a V shown.
const twoWords = toSamples(withoutWord(signs, 'water'));
const unknown = nearestWord(seen, twoWords, K);
assert('a shape never taught is farther than the limit', unknown.distance > LIMIT);

// --- the hold rule ---
const W = { word: 'water', confidence: 1, distance: 0.1 };
const Y = { word: 'yes', confidence: 0.8, distance: 0.1 };
const FAR = { word: 'water', confidence: 0.6, distance: LIMIT + 0.2 };
function run(frames) {
  const rule = createHoldRule({ holdMs: HOLD, maxDistance: LIMIT });
  return frames.map(([guess, t]) => rule.step(guess, t));
}
const frames = (guess, from, to, every = 33) => {
  const out = [];
  for (let t = from; t <= to; t += every) out.push([guess, t]);
  return out;
};
const accepted = (results) => results.filter((r) => r.status === 'accepted').map((r) => r.word);

let r = run(frames(W, 0, 990));
assert('0.99 s of one word: not yet accepted', accepted(r).length === 0);
assert('the bar fills while holding', r.at(-1).status === 'holding' && r.at(-1).progress > 0.95);
r = run(frames(W, 0, 1100));
assert('1 s of one word: accepted once', accepted(r).join() === 'water');
r = run([...frames(W, 0, 600), [Y, 633], ...frames(W, 666, 1500)]);
assert('a one-frame flicker restarts the count', accepted(r).length === 0);
r = run([...frames(W, 0, 600), [Y, 633], ...frames(W, 666, 1700)]);
assert('... and a full 1 s after the flicker is accepted', accepted(r).join() === 'water');
r = run(frames(FAR, 0, 2000));
assert('too far: "No match", never accepted', r.every((x) => x.status === 'nomatch'));
r = run(frames(W, 0, 3500));
assert('held for 3.5 s: accepted once, not three times', accepted(r).join() === 'water');
assert('after accepting, the frames say "kept"', r.at(-1).status === 'kept');
r = run([...frames(W, 0, 1100), ...frames(Y, 1133, 1400), ...frames(W, 1433, 2600)]);
assert('a short break by another word does not allow a repeat', accepted(r).join() === 'water');
r = run([...frames(W, 0, 1100), [null, 1133], ...frames(W, 1166, 2300)]);
assert('the hand leaves and comes back: the word may come again', accepted(r).join() === 'water,water');
r = run([...frames(W, 0, 1100), ...frames(Y, 1133, 2300), ...frames(W, 2333, 3500)]);
assert('another word accepted in between: water, yes, water', accepted(r).join() === 'water,yes,water');
r = run([[null, 0]]);
assert('no hand: "nohand"', r[0].status === 'nohand');

// --- storage, per user ---
function fakeStorage() {
  const data = new Map();
  return { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)), data };
}
const store = fakeStorage();
const get = () => store;
const a = { email: 'a@example.com' };
const b = { email: 'b@example.com' };
assert('key per email', signsKey(a) === 'vaani.signs.a@example.com');
assert('key "local" without sign-in', signsKey(null) === 'vaani.signs.local' && signsKey({}) === 'vaani.signs.local');
assert('nothing saved: {}', Object.keys(loadSigns(a, get)).length === 0);
assert('save returns true', saveSigns(a, signs, get) === true);
const back = loadSigns(a, get);
assert('user a gets their 3 words back', Object.keys(back).sort().join() === 'hello,water,yes');
assert('user b sees none of them', Object.keys(loadSigns(b, get)).length === 0);
assert('numbers are rounded to 4 decimals', back.water[0].every((n) => Math.abs(n * 10000 - Math.round(n * 10000)) < 1e-6));
assert('forget removes only that word', Object.keys(withoutWord(back, 'yes')).sort().join() === 'hello,water');
store.data.set(signsKey(b), 'not json');
assert('broken stored text: {}', Object.keys(loadSigns(b, get)).length === 0);
const broken = () => { throw new Error('blocked'); };
assert('storage that throws on read: {}', Object.keys(loadSigns(a, broken)).length === 0);
assert('storage that throws on write: false', saveSigns(a, signs, broken) === false);

// --- the zoom's FLIP transform ---
const screen = { left: 200, top: 300, width: 270, height: 200 };
const full = { left: 110, top: 120, width: 900, height: 566 };
const t = flipTransform(screen, full);
const m = t.match(/translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\(([\d.]+), ([\d.]+)\)/);
const [dx, dy, sx, sy] = m.slice(1).map(Number);
assert('FLIP: the full box, transformed, lands on the TV screen (top-left)', full.left + dx === screen.left && full.top + dy === screen.top);
assert('FLIP: ... and has the screen\'s size', Math.abs(full.width * sx - screen.width) < 1e-9 && Math.abs(full.height * sy - screen.height) < 1e-9);

// --- why MediaPipe did not load (modelError.js) ---
const FILE = '/mediapipe/holistic_landmarker.task';
assert('file there: no problem', fileProblem(FILE, 200, 'application/octet-stream') === null);
assert('404: missing, and says how to fetch it', /missing: run "npm run mediapipe"/.test(fileProblem(FILE, 404, 'text/plain')));
assert('the app page instead (200 text/html): missing', /missing/.test(fileProblem(FILE, 200, 'text/html; charset=utf-8')));
assert('another status: named', fileProblem(FILE, 502, null) === `${FILE} answered HTTP 502`);
assert('Error: its message', errorText(new Error('Failed to fetch')) === 'Failed to fetch');
assert('Error without a message: its name', errorText(new TypeError()) === 'TypeError');
assert('a thrown string: itself', errorText('bad model') === 'bad model');
const loadEvent = { type: 'error', target: { src: 'http://x/mediapipe/wasm/vision_wasm_internal.js' } };
assert('a script\'s error event: its type and file', errorText(loadEvent) === '"error" event from http://x/mediapipe/wasm/vision_wasm_internal.js');
assert('anything else: as text', errorText(undefined) === 'undefined');

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
