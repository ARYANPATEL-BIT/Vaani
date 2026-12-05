/**
 * SignCaption -- the strip under the camera where accepted signs line up.
 * The word still being held shows at the end, outlined; an accepted word
 * drops in solid (0.6 s, no drop under reduced motion).
 *
 * "Send sentence ↵" sends the caption as user.text through the same path
 * as the Write in box (talk/useWriteIn.js, source 'signed'). The caption
 * is emptied only when the server accepts it; a refusal keeps it and shows
 * the note under the strip.
 */

import { SIGN } from './signContent.js';

export default function SignCaption({ words, ghost, writeIn, onClear, reducedMotion }) {
  const sending = writeIn.inFlight === 'signed';
  const note = writeIn.notes.signed;
  const send = () => writeIn.submit(words.join(' '), 'signed', onClear);

  return (
    <section className="sg-caption" aria-label={SIGN.caption}>
      <span className="tk-mono sg-caption-label"><span className="tk-ring" aria-hidden="true" />{SIGN.caption}</span>
      <p className="tk-cd sg-caption-words" aria-live="polite">
        {words.length === 0 && !ghost && <span className="tk-mono sg-caption-empty">{SIGN.captionEmpty}</span>}
        {words.map((w, i) => (
          // key by position: the same word may appear twice in a sentence.
          <span key={i} className={i === words.length - 1 && !reducedMotion ? 'sg-drop' : undefined}>{w}</span>
        ))}
        {ghost && <span className="sg-outline sg-grey" aria-hidden="true">{ghost}</span>}
      </p>
      <div className="sg-caption-actions">
        <button type="button" className="tk-mono sg-btn-line" onClick={() => { onClear(); writeIn.clearNote('signed'); }}>
          {SIGN.clear}
        </button>
        <button type="button" className="tk-mono sg-btn-light" disabled={words.length === 0 || sending} onClick={send}>
          {SIGN.sendSentence}
        </button>
      </div>
      {note && (
        <p className="tk-mono sg-caption-note" role="status"><span className="tk-write-ring" aria-hidden="true" />{note}</p>
      )}
    </section>
  );
}
