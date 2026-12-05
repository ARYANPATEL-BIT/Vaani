/**
 * handMath.js -- turning one hand into numbers that can be compared, and
 * finding the taught word nearest to it. Pure: no React, no browser, no
 * MediaPipe. Node tests it (sign.test.js).
 *
 * A "hand" is what MediaPipe's HandLandmarker returns for one hand: 21
 * landmarks, each { x, y, z }. x and y are 0..1 across the video picture;
 * z is depth, on roughly the same scale as x. Landmark 0 is the wrist and
 * landmark 9 is the knuckle at the base of the middle finger.
 *
 * Nothing here reads config.js: config.js touches import.meta.env, which
 * plain Node does not have. The callers pass k and the limits in.
 */

const WRIST = 0;
const MIDDLE_KNUCKLE = 9;
export const LANDMARKS = 21;

/**
 * Normalise a hand so that WHERE it is in the picture and HOW FAR it is from
 * the camera stop mattering; only its SHAPE is left.
 *   1. Move: subtract the wrist from every point, so the wrist is at 0,0,0.
 *   2. Scale: divide by the wrist-to-middle-knuckle length (the palm), so a
 *      hand near the camera (big in the picture) and the same hand far away
 *      (small) give the same numbers.
 * Rotation is NOT removed on purpose: in many signs the angle of the hand is
 * part of the meaning.
 *
 * `aspect` (picture width / height): MediaPipe gives x as a share of the
 * WIDTH and y as a share of the HEIGHT. On a 16:9 camera one unit of x is
 * 1.78 times longer than one unit of y, so x is multiplied by the aspect
 * first, to measure both in the same unit.
 *
 * @param {{x:number,y:number,z:number}[]} hand - 21 landmarks
 * @param {number} [aspect=1] - the video's width / height
 * @returns {number[] | null} 63 numbers (x,y,z per landmark), or null when
 *   the hand is not usable (wrong length, or a palm of zero size).
 */
export function normaliseHand(hand, aspect = 1) {
  if (!Array.isArray(hand) || hand.length !== LANDMARKS) return null;
  const pts = hand.map((p) => ({ x: p.x * aspect, y: p.y, z: p.z * aspect }));
  const w = pts[WRIST];
  const m = pts[MIDDLE_KNUCKLE];
  const palm = Math.hypot(m.x - w.x, m.y - w.y, m.z - w.z);
  if (!(palm > 0)) return null;
  const out = new Array(LANDMARKS * 3);
  for (let i = 0; i < LANDMARKS; i++) {
    out[i * 3] = (pts[i].x - w.x) / palm;
    out[i * 3 + 1] = (pts[i].y - w.y) / palm;
    out[i * 3 + 2] = (pts[i].z - w.z) / palm;
  }
  return out;
}

/**
 * How different two normalised hands are: the root-mean-square distance
 * between matching landmarks. The unit is "palm lengths": 0.1 means a
 * typical point is about a tenth of a palm away from where it was taught.
 */
export function handDistance(a, b) {
  let sum = 0;
  for (let i = 0; i < a.length; i++) {
    const d = a[i] - b[i];
    sum += d * d;
  }
  return Math.sqrt(sum / LANDMARKS);
}

/**
 * k-nearest neighbours. Measure the distance from `vec` to every stored
 * snapshot, keep the k closest, and let them vote: the word named most often
 * wins. A tie goes to the word whose closest snapshot is nearer.
 *
 * @param {number[]} vec - a normalised hand
 * @param {{word:string, vec:number[]}[]} samples - every taught snapshot
 * @param {number} k
 * @returns {{word:string, confidence:number, distance:number} | null}
 *   confidence: the share of the k that named the winner (4 of 5 = 0.8);
 *   distance: the winner's nearest snapshot. null when nothing is taught.
 */
export function nearestWord(vec, samples, k) {
  if (!vec || samples.length === 0) return null;
  const near = samples
    .map((s) => ({ word: s.word, d: handDistance(vec, s.vec) }))
    .sort((a, b) => a.d - b.d)
    .slice(0, k);
  // Votes per word, and each word's nearest distance (for ties and the limit).
  const votes = new Map();
  for (const n of near) {
    const v = votes.get(n.word) ?? { count: 0, d: n.d };
    v.count += 1;
    votes.set(n.word, v);
  }
  let best = null;
  for (const [word, v] of votes) {
    if (!best || v.count > best.count || (v.count === best.count && v.d < best.d)) {
      best = { word, count: v.count, d: v.d };
    }
  }
  return { word: best.word, confidence: best.count / near.length, distance: best.d };
}
