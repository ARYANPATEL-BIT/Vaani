/**
 * holdRule.js -- when a guess becomes an accepted word. Pure: the caller
 * passes the clock in, so Node can test it with made-up times (sign.test.js).
 *
 * The recogniser guesses on every video frame, and a guess can flicker
 * (WATER, WATER, YES, WATER...) while the hand moves between signs. Taking
 * every guess would fill the caption with noise. So:
 *   - a word is accepted only when it has won EVERY frame for holdMs in a
 *     row, and its distance is under maxDistance;
 *   - any break (another word, "No match", the hand gone) starts the count
 *     again;
 *   - once accepted, the same word is not accepted again until the hand
 *     leaves the picture or another word is accepted. Holding a sign for
 *     3 s therefore gives one WATER, not three.
 *
 * step() returns what the screen shows:
 *   { status: 'nohand' }
 *   { status: 'nomatch', distance }
 *   { status: 'holding', word, confidence, distance, progress }  progress 0..1
 *   { status: 'accepted', word, ... }  on exactly ONE frame: add it to the caption
 *   { status: 'kept', word, ... }      still held after being accepted
 */

export function createHoldRule({ holdMs, maxDistance }) {
  let candidate = null; // the word on a winning streak
  let since = 0;        // when that streak began
  let lastAccepted = null;

  /**
   * @param {{word:string, confidence:number, distance:number} | null} guess
   *   null means no hand in the picture.
   * @param {number} now - milliseconds, any steady clock
   */
  function step(guess, now) {
    if (!guess) {
      candidate = null;
      lastAccepted = null; // the hand left: the same word may come again
      return { status: 'nohand' };
    }
    if (guess.distance > maxDistance) {
      candidate = null; // a break in the streak
      return { status: 'nomatch', distance: guess.distance };
    }
    if (guess.word !== candidate) {
      candidate = guess.word;
      since = now;
    }
    const base = { word: guess.word, confidence: guess.confidence, distance: guess.distance };
    if (guess.word === lastAccepted) return { ...base, status: 'kept', progress: 1 };
    const progress = Math.min(1, (now - since) / holdMs);
    if (progress < 1) return { ...base, status: 'holding', progress };
    lastAccepted = guess.word;
    return { ...base, status: 'accepted', progress: 1 };
  }

  /** Forget everything, for example when the panel switches to Teach. */
  function reset() {
    candidate = null;
    lastAccepted = null;
  }

  return { step, reset };
}
