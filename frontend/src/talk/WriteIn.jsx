/**
 * WriteIn -- the text box under the Script: type a message and Vaani
 * answers it out loud, like a spoken turn (user.text, contracts.md 2.10).
 * StudioPage.jsx always renders it: under the Script, and on a phone
 * under the mini Script.
 *
 * Enter sends; Shift+Enter makes a new line. While the IME is composing
 * (Hindi or other input methods), Enter belongs to the IME, not to us.
 * The send itself, the page's checks and the server's answer are in
 * useWriteIn.js; this component owns only what is in the box.
 *
 * A refused message stays in the box. The note under it is quiet text
 * (role="status": read out politely, never as an alert).
 */

import { useState } from 'react';
import { USER_TEXT_MAX_CHARS } from '../turnState/turnContracts.js';
import { isOverLimit, WRITE_IN_NOTES } from './writeIn.js';
import { WRITE_IN } from './talkContent.js';
import './writeIn.css';

export default function WriteIn({ writeIn, id = 'write-in' }) {
  const [text, setText] = useState('');
  const sending = writeIn.inFlight === 'typed';
  const over = isOverLimit(text);
  // Over the limit: the README's note shows at once, and Send is off.
  const note = over ? WRITE_IN_NOTES.tooLong : writeIn.notes.typed;

  const send = () => {
    // onAccepted runs when the server starts the turn: only then is the box emptied.
    writeIn.submit(text, 'typed', () => setText(''));
  };

  const onKeyDown = (event) => {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    send();
  };

  return (
    <form className="tk-write" aria-label={WRITE_IN.label}
      onSubmit={(event) => { event.preventDefault(); send(); }}>
      <label className="tk-write-field" htmlFor={id}>
        <span className="tk-mono tk-write-head">
          <span>{WRITE_IN.label}</span>
          <span className={over ? 'tk-write-over' : undefined}>{WRITE_IN.counter(text.length, USER_TEXT_MAX_CHARS)}</span>
        </span>
      </label>
      <textarea id={id} className="tk-write-box" rows={2} value={text} readOnly={sending}
        placeholder={WRITE_IN.placeholder} aria-label={WRITE_IN.aria} aria-invalid={over || undefined}
        aria-describedby={note ? `${id}-note` : undefined}
        onChange={(event) => { setText(event.target.value); if (writeIn.notes.typed) writeIn.clearNote('typed'); }}
        onKeyDown={onKeyDown} />
      <div className="tk-write-actions">
        <button type="submit" className="tk-mono tk-write-send" disabled={!text.trim() || over || sending}>
          {sending ? WRITE_IN.sending : WRITE_IN.send}
        </button>
      </div>
      {note && (
        <p id={`${id}-note`} className="tk-mono tk-write-note" role="status">
          <span className="tk-write-ring" aria-hidden="true" />{note}
        </p>
      )}
    </form>
  );
}
