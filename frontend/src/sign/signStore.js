/**
 * signStore.js -- the ONE place that keeps a user's taught signs. Same
 * pattern as lecture/introSeen.js: this browser's localStorage, one key
 * per user:
 *   vaani.signs.<email>   signed in with Google
 *   vaani.signs.local     auth is off on the server (no email)
 *
 * What is stored: { "<word>": [ snapshot, snapshot, ... ] }, where each
 * snapshot is a normalised hand (handMath.js normaliseHand, 63 numbers),
 * rounded to 4 decimals to keep the stored text small. Never a picture.
 *
 * getStorage is a function, as in introSeen.js: in some browsers merely
 * reading window.localStorage throws when site data is blocked.
 */

const PREFIX = 'vaani.signs.';
const round = (n) => Math.round(n * 10000) / 10000;

/** The storage key for this user (`me` is what the sign-in gate returned). */
export function signsKey(me) {
  return PREFIX + (me && me.email ? me.email : 'local');
}

/** This user's signs, or {} when there are none or storage cannot be read. */
export function loadSigns(me, getStorage = () => window.localStorage) {
  try {
    const raw = getStorage().getItem(signsKey(me));
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

/** Save all of this user's signs. Returns false if storage refused (full or blocked). */
export function saveSigns(me, signs, getStorage = () => window.localStorage) {
  try {
    getStorage().setItem(signsKey(me), JSON.stringify(signs));
    return true;
  } catch {
    return false;
  }
}

/** A copy of `signs` with `word` taught from these snapshots (replacing any old ones). */
export function withWord(signs, word, snapshots) {
  return { ...signs, [word]: snapshots.map((v) => v.map(round)) };
}

/** A copy of `signs` without `word`. */
export function withoutWord(signs, word) {
  const next = { ...signs };
  delete next[word];
  return next;
}

/** Every snapshot as { word, vec }, the shape handMath.nearestWord reads. */
export function toSamples(signs) {
  return Object.entries(signs).flatMap(([word, vecs]) => vecs.map((vec) => ({ word, vec })));
}
