/**
 * SignWords -- the taught words as pills under the camera (Teach mode).
 * Each pill has × ("Forget water"), which asks first, inside the pill:
 * "Forget Please?" Keep / Forget. The word being captured shows as a
 * dashed pill with its count.
 */

import { useState } from 'react';
import { SIGN_SNAPSHOTS } from '../config.js';
import { SIGN } from './signContent.js';

export default function SignWords({ words, capture, onForget }) {
  const [asking, setAsking] = useState(null);
  const shown = capture && !words.includes(capture.word) ? [...words, capture.word] : words;

  return (
    <ul className="sg-words" aria-label={SIGN.wordsLabel}>
      {shown.map((w) => {
        if (capture?.word === w) {
          return (
            <li key={w} className="sg-pill sg-pill-capturing">
              <span className="tk-cd">{w}</span>
              <span className="tk-mono sg-pill-count">{SIGN.count(capture.count, SIGN_SNAPSHOTS)}</span>
            </li>
          );
        }
        if (asking === w) {
          return (
            <li key={w} className="sg-pill sg-pill-asking" role="alertdialog" aria-label={SIGN.forget(w)}>
              <span className="tk-cd">{SIGN.forgetAsk}</span>
              <button type="button" className="tk-mono sg-pill-btn" onClick={() => setAsking(null)}>{SIGN.keep}</button>
              <button type="button" className="tk-mono sg-pill-btn sg-pill-yes"
                onClick={() => { setAsking(null); onForget(w); }}>{SIGN.forgetYes}</button>
            </li>
          );
        }
        return (
          <li key={w} className="sg-pill">
            <span className="tk-cd">{w}</span>
            <button type="button" className="sg-pill-x" aria-label={SIGN.forget(w)} onClick={() => setAsking(w)}>×</button>
          </li>
        );
      })}
    </ul>
  );
}
