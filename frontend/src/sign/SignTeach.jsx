/**
 * SignTeach -- the lower third in Teach mode: the word box, Capture, and
 * the 30 boxes that fill as snapshots are taken (useSigns.js takes them,
 * only from frames with a hand). Capture is off while the word is empty.
 * Enter in the word box captures too.
 */

import { useState } from 'react';
import { SIGN_SNAPSHOTS, SIGN_WORD_MAX_CHARS } from '../config.js';
import { SIGN } from './signContent.js';

export default function SignTeach({ capture, onCapture, disabled }) {
  const [word, setWord] = useState('');
  const capturing = capture !== null;
  const count = capture?.count ?? 0;
  const go = () => { if (word.trim() && !capturing && !disabled) onCapture(word); };

  return (
    <div className="sg-teach">
      <label className="sg-teach-word">
        <span className="tk-mono sg-dim">{SIGN.word}</span>
        <input className="tk-cd" value={word} aria-label={SIGN.wordAria} maxLength={SIGN_WORD_MAX_CHARS} readOnly={capturing}
          onChange={(e) => setWord(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); go(); } }} />
      </label>
      <button type="button" className={`tk-mono sg-capture${capturing ? ' sg-capture-on' : ''}`}
        disabled={!word.trim() || capturing || disabled} onClick={go}>
        <span className="sg-capture-dot" aria-hidden="true" />
        {capturing ? SIGN.capturing : SIGN.capture}
      </button>
      <div className="sg-boxes-wrap">
        <span className="tk-mono sg-boxes-count" role="status">{SIGN.count(count, SIGN_SNAPSHOTS)}</span>
        <div className="sg-boxes" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${SIGN_SNAPSHOTS}, 1fr)` }}>
          {Array.from({ length: SIGN_SNAPSHOTS }, (_, i) => <span key={i} className={i < count ? 'sg-box sg-box-on' : 'sg-box'} />)}
        </div>
      </div>
    </div>
  );
}
