/**
 * Ticker -- the red mono marquee. The phrase list is drawn twice in a row
 * and the strip slides left by exactly half its width, then jumps back:
 * because both halves are identical, the jump is invisible and the loop is
 * seamless. Decorative (every phrase is said elsewhere on the page), so it
 * is hidden from screen readers. It stops on hover and under reduced motion.
 * Each copy repeats the phrases TICKER.repeat times: a copy narrower than
 * the screen would leave an empty gap on the right just before the jump.
 */

import { BRAND, TICKER } from './landingContent.js';

const PHRASES = Array.from({ length: TICKER.repeat }, () => TICKER.phrases).flat();

function Phrases() {
  return (
    <span className="lp-tick-run">
      {PHRASES.map((p, i) => (
        <span key={i}>
          {p === '<hindi>' ? <span className="lp-dv">{BRAND.hindiWord}</span> : p}
          {' ／ '}
        </span>
      ))}
    </span>
  );
}

export default function Ticker() {
  return (
    <div className="lp-ticker" aria-hidden="true">
      <div className="lp-tick lp-mono" style={{ '--lp-tick-s': `${TICKER.repeat * TICKER.secondsPerRepeat}s` }}>
        <Phrases />
        <Phrases />
      </div>
    </div>
  );
}
