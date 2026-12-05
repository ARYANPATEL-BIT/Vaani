/**
 * SignGuess -- the lower third in Sign mode: the live guess and its hold.
 *
 *   no signs taught   "No signs yet" (outlined, grey) + Teach your first sign
 *   no hand           nothing
 *   too far           "No match" (outlined, grey) + "Confidence too low"
 *   holding           the word OUTLINED, "Hold 0.7 / 1.0 s", confidence, bar
 *   accepted / kept   the word SOLID, the bar full
 *
 * In the dev build only, the live distance and the limit are shown too, so
 * SIGN_MAX_DISTANCE in config.js can be tuned with a real camera.
 * `import.meta.env.DEV` is replaced by false in a production build, and the
 * whole branch is removed there.
 */

import { SIGN_HOLD_MS, SIGN_MAX_DISTANCE } from '../config.js';
import { SIGN } from './signContent.js';

function DevDistance({ distance }) {
  if (!import.meta.env.DEV || distance === undefined) return null;
  return <span className="tk-mono sg-dev">{`d ${distance.toFixed(3)} / ${SIGN_MAX_DISTANCE}`}</span>;
}

export default function SignGuess({ live, taught, onTeach, reducedMotion }) {
  if (taught === 0) {
    return (
      <div className="sg-guess">
        <p className="tk-cd sg-word sg-outline sg-grey">{SIGN.noSigns}</p>
        <button type="button" className="tk-mono sg-btn-light" onClick={onTeach}>{SIGN.teachFirst}</button>
      </div>
    );
  }
  if (!live || live.status === 'nohand') return null;
  if (live.status === 'nomatch') {
    return (
      <div className="sg-guess">
        <p className="tk-cd sg-word sg-outline sg-grey">{SIGN.noMatch}</p>
        <div className="sg-meter">
          <span className="tk-mono sg-meter-row"><DevDistance distance={live.distance} /><span>{SIGN.tooLow}</span></span>
        </div>
      </div>
    );
  }
  const solid = live.status !== 'holding';
  const held = (live.progress * SIGN_HOLD_MS) / 1000;
  return (
    <div className="sg-guess">
      <p className={`tk-cd sg-word${solid ? '' : ' sg-outline'}${solid && !reducedMotion ? ' sg-solidify' : ''}`}
        aria-live="polite">{live.word}</p>
      <div className="sg-meter">
        <span className="tk-mono sg-meter-row">
          <span>{SIGN.hold(held, SIGN_HOLD_MS / 1000)}</span>
          <span className="sg-bright">{SIGN.confidence(live.confidence)}</span>
        </span>
        <span className="sg-bar" aria-hidden="true"><span style={{ width: `${live.progress * 100}%` }} /></span>
        <DevDistance distance={live.distance} />
      </div>
    </div>
  );
}
