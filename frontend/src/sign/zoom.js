/**
 * zoom.js -- the TV-to-camera zoom, done the FLIP way.
 *
 * FLIP = First, Last, Invert, Play:
 *   First  measure where the element is now (the TV's screen).
 *   Last   move it to where it ends (the full camera box) and measure again.
 *   Invert apply a transform that makes it LOOK as if it were still at
 *          First (shifted and shrunk), before the browser paints.
 *   Play   animate that transform away to none.
 * Only transform (and opacity) animate, which the browser can do on the
 * graphics card without redoing the page layout every frame.
 *
 * flipTransform is pure (Node tests it in sign.test.js). zoom() uses the
 * Web Animations API (element.animate), which returns an Animation with a
 * .finished promise: the panel waits on it before stopping the camera.
 *
 * zoom() never cancels its own animations. They run with fill 'both', so at
 * the end they HOLD the last frame (the TV grown and invisible). Cancelling
 * drops that hold and the element shows its own CSS again: for the TV that
 * means "full size and fully visible". So the panel (SignPanel.jsx) cancels
 * them itself, and only in the same React commit that removes the TV from
 * the page: then no frame can ever be painted with the TV back.
 */

/**
 * The transform that puts a box measured at `last` over the box `first`,
 * with transform-origin at the top-left corner.
 * @param {{left:number, top:number, width:number, height:number}} first
 * @param {{left:number, top:number, width:number, height:number}} last
 */
export function flipTransform(first, last) {
  const sx = first.width / last.width;
  const sy = first.height / last.height;
  return `translate(${first.left - last.left}px, ${first.top - last.top}px) scale(${sx}, ${sy})`;
}

/**
 * Animate the camera box between the TV's screen rectangle and its own, and
 * the TV picture along with it (it grows with the screen and fades out in
 * the first 60 %). Reverse plays the same thing backwards.
 *
 * @param {object} o
 * @param {HTMLElement} o.cam - the camera box, already at its full size
 * @param {DOMRect} o.screen - the TV screen's rectangle (First)
 * @param {HTMLElement|null} o.tv - the TV picture (may be gone)
 * @param {boolean} o.reverse - true when closing
 * @param {number} o.ms
 * @param {string} o.easing
 * @returns {Promise<Animation[]>} the animations, once all have finished,
 *   still holding their last frame: the caller cancels them when it is safe
 */
export function zoom({ cam, screen, tv, reverse, ms, easing }) {
  const last = cam.getBoundingClientRect();
  // A box with no size cannot be scaled from or to: show the end state at once.
  if (!screen.width || !screen.height || !last.width || !last.height) return Promise.resolve([]);
  const small = flipTransform(screen, last);
  const big = 'translate(0px, 0px) scale(1, 1)';
  const opts = { duration: ms, easing, fill: 'both' };
  cam.style.transformOrigin = '0 0';
  const anims = [cam.animate([{ transform: small }, { transform: big }], { ...opts, direction: reverse ? 'reverse' : 'normal' })];
  if (tv) {
    // The TV moves exactly as its screen does: scaled about the screen's
    // top-left corner, so the screen lands on the full camera box.
    const tvRect = tv.getBoundingClientRect();
    tv.style.transformOrigin = `${screen.left - tvRect.left}px ${screen.top - tvRect.top}px`;
    const grow = `translate(${last.left - screen.left}px, ${last.top - screen.top}px) `
      + `scale(${last.width / screen.width}, ${last.height / screen.height})`;
    anims.push(tv.animate([
      { transform: big, opacity: 1 },
      { opacity: 0, offset: 0.6 },
      { transform: grow, opacity: 0 },
    ], { ...opts, direction: reverse ? 'reverse' : 'normal' }));
  }
  // .finished rejects if an animation is cancelled before its end: then
  // there is nothing left to hold, so hand back an empty list.
  return Promise.all(anims.map((a) => a.finished)).then(() => anims, () => []);
}
