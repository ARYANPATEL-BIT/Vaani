/**
 * LectureHeader -- the /lecture header, in the /talk header's style:
 * "File 003 — lecture / Lecture." on the left, the step dial in the middle,
 * the lamp on the right.
 *
 * The step dial is /talk's station dial used as a progress strip: four
 * steps (Plan, Tape, Processing, Report) over a tick ruler, with the red
 * needle under the current one. `step` is its index in STEPS, or null on
 * the list (no lecture open: no needle). Steps before the current one are
 * drawn in ink, the ones after it are muted.
 *
 * text and steps: the header's words and the dial's steps; Observe's own
 * (lectureContent.js) unless given. /interview passes its own
 * (interviewContent.js HEADER and STEPS) and draws the same header.
 *
 * lamp: { tone, text } from LAMP in lectureContent.js. It is not a live
 * region: while recording it holds a clock that changes every second, and
 * a screen reader would read it out each time.
 */

import { VaaniIcon } from '../components/brand/VaaniLogo.jsx';
import { STEPS, TEXT } from './lectureContent.js';

export default function LectureHeader({ step = null, lamp, text = TEXT, steps = STEPS }) {
  const pct = (i) => `${((i + 0.5) / steps.length) * 100}%`;
  return (
    <header className="tk-header lc-header">
      <div className="tk-brand">
        <span className="tk-phone-only tk-brand-mark" aria-hidden="true"><VaaniIcon size={28} ink="var(--tk-text)" paper="var(--tk-bg)" /></span>
        <span className="tk-mono tk-file tk-wide-only">{text.file}</span>
        <span className="tk-cd tk-title">{text.title}<span className="tk-dot" aria-hidden="true">.</span></span>
      </div>

      <div className="tk-dial lc-steps tk-wide-only" role="group" aria-label={text.steps}>
        <span className="tk-mono tk-dial-label">{text.stepsLabel}</span>
        <div className="tk-dial-ticks" aria-hidden="true" />
        {step !== null && <span className="tk-dial-needle" style={{ left: pct(step) }} aria-hidden="true" />}
        {steps.map((name, i) => {
          let cls = 'lc-step';
          if (step !== null && i < step) cls += ' lc-step-past';
          if (i === step) cls += ' lc-step-now';
          return (
            <span key={name} className={`tk-mono ${cls}`} style={{ left: pct(i) }}
              aria-current={i === step ? 'step' : undefined}>
              {String(i + 1).padStart(2, '0')} {name}
            </span>
          );
        })}
      </div>

      <p className={`tk-mono lc-lamp lc-lamp-${lamp.tone}`}>
        <span className="lc-lamp-dot" aria-hidden="true" />
        {lamp.text}
      </p>
    </header>
  );
}
