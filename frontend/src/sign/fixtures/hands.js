/**
 * hands.js -- SYNTHETIC hand landmark fixtures for sign.test.js.
 *
 * These were NOT recorded from a camera: none was available when this code
 * was written. They are four hand shapes drawn by hand, point by point, in
 * the layout MediaPipe's HandLandmarker uses (21 landmarks: 0 wrist, 1-4
 * thumb, 5-8 index, 9-12 middle, 13-16 ring, 17-20 pinky; the y axis points
 * DOWN the picture, so raised fingers have smaller y). Units: one palm
 * (wrist to the middle knuckle) is 1 long.
 *
 * placeHand() puts a shape into a picture the way a camera would: moved,
 * scaled (near or far), squeezed by the picture's aspect ratio, with a
 * small seeded jitter so no two snapshots are identical. Replace these with
 * real recordings once a camera run has produced some.
 */

const open = [
  [0, 0, 0],
  [-0.35, -0.15, 0], [-0.6, -0.35, 0], [-0.8, -0.5, 0], [-0.95, -0.65, 0],
  [-0.3, -0.9, 0], [-0.35, -1.3, 0], [-0.38, -1.55, 0], [-0.4, -1.8, 0],
  [0, -1, 0], [0, -1.45, 0], [0, -1.75, 0], [0, -2.0, 0],
  [0.25, -0.92, 0], [0.3, -1.35, 0], [0.33, -1.6, 0], [0.35, -1.82, 0],
  [0.45, -0.8, 0], [0.55, -1.1, 0], [0.6, -1.3, 0], [0.65, -1.48, 0],
];

const fist = [
  [0, 0, 0],
  [-0.35, -0.15, 0], [-0.5, -0.4, -0.05], [-0.4, -0.65, -0.1], [-0.2, -0.75, -0.15],
  [-0.3, -0.9, 0], [-0.35, -1.15, -0.1], [-0.3, -0.95, -0.15], [-0.25, -0.8, -0.15],
  [0, -1, 0], [0, -1.25, -0.1], [0.02, -1.05, -0.15], [0.03, -0.88, -0.15],
  [0.25, -0.92, 0], [0.28, -1.15, -0.1], [0.27, -0.97, -0.15], [0.25, -0.82, -0.15],
  [0.45, -0.8, 0], [0.5, -1.0, -0.1], [0.48, -0.86, -0.15], [0.45, -0.74, -0.15],
];

// Index finger up, the rest curled.
const point = fist.map((p, i) => (i >= 5 && i <= 8 ? open[i] : p));
// Index and middle up (a V), the rest curled.
const vee = fist.map((p, i) => (i >= 5 && i <= 12 ? open[i] : p));

export const SHAPES = { open, fist, point, vee };

/** A small seeded random number generator (mulberry32), so tests repeat exactly. */
function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * One hand as MediaPipe would report it.
 * @param {string} shape - a key of SHAPES
 * @param {object} o
 * @param {number} o.cx, o.cy - where the wrist is in the picture (0..1)
 * @param {number} o.size - one palm as a share of the picture's HEIGHT
 * @param {number} [o.aspect=1] - picture width / height
 * @param {number} [o.jitter=0] - random wobble per point, in palms
 * @param {number} [o.seed=1]
 */
export function placeHand(shape, { cx, cy, size, aspect = 1, jitter = 0, seed = 1 }) {
  const rnd = seeded(seed);
  const wob = () => (rnd() * 2 - 1) * jitter;
  return SHAPES[shape].map(([x, y, z]) => ({
    x: cx + ((x + wob()) * size) / aspect,
    y: cy + (y + wob()) * size,
    z: ((z + wob()) * size) / aspect,
  }));
}
