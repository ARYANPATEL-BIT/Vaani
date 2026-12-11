/**
 * CutBand -- "Say 'wait'." beside the portrait of a woman raising her hand.
 * She is the one cutting in, so the picture itself never moves and is
 * never cut: it is one plain image.
 *
 * The cut lands on Vaani instead. In the empty paper left of her hand sits
 * a thin grey strip, Vaani's voice as a waveform. On scroll (CSS
 * scroll-driven animation in sections.css) a red cut line with its tag
 * drops onto the strip, and the bars after the line go flat: Vaani stops
 * mid-word. Without scroll-driven CSS, or under reduced motion, the strip
 * simply shows that end: the line in place and the wave already cut.
 */

import { CUT_BAND, IMAGES } from './landingContent.js';

const { wave, strip } = CUT_BAND;
const CUT_INDEX = Math.round(wave.bars * wave.cutAt);
// Bar heights in % of the strip, from the seed: the same on every visit.
const BARS = Array.from({ length: wave.bars }, (_, k) => ({
  h: Math.round((Math.abs(Math.sin(k * 0.67 * wave.seed + wave.seed)) * 0.7 + 0.3) * 100),
  after: k >= CUT_INDEX,
}));

// { left: 3, ... } -> { left: '3%', ... } for an inline style.
const pct = (box) => Object.fromEntries(Object.entries(box).map(([k, v]) => [k, `${v}%`]));

export default function CutBand() {
  const [before, red, after] = CUT_BAND.title;
  return (
    <section className="lp-cutband" aria-labelledby="lp-cut-title">
      <div className="lp-cutband-text">
        <p className="lp-mono lp-eyebrow">{CUT_BAND.eyebrow}</p>
        <h2 id="lp-cut-title" className="lp-cd lp-cutband-title">
          {before}<span className="lp-red-text">{red}</span>{after}
        </h2>
        <p className="lp-cutband-p">{CUT_BAND.text}</p>
      </div>
      <div className="lp-moment">
        <img src={IMAGES.portrait} alt={CUT_BAND.alt} className="lp-moment-img"
          loading="lazy" decoding="async" />
        {/* A picture of the idea; the heading and the line under it say it in words. */}
        <div className="lp-moment-wave" aria-hidden="true" style={pct(strip)}>
          <span className="lp-mono lp-moment-label">{wave.label}</span>
          <div className="lp-moment-bars">
            {BARS.map((b, k) => (
              <span key={k} className={b.after ? 'lp-mbar lp-mbar-after' : 'lp-mbar'} style={{ height: `${b.h}%` }} />
            ))}
            <span className="lp-moment-cut" style={{ left: `${(CUT_INDEX / wave.bars) * 100}%` }}>
              <span className="lp-mono lp-cut-tag">{CUT_BAND.tag}</span>
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
