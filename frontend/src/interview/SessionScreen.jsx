/**
 * SessionScreen -- the live mock interview, one question at a time
 * (SHARED PROTOCOL v0.14). Everything it shows comes from sessionState.js
 * through useInterviewSession.js:
 *   "Question 3 of 9", the question (spoken automatically), Replay
 *   the interviewer's words as they are spoken (a caption)
 *   voice: the big hold-to-talk button (HoldToTalk.jsx), or the space bar
 *   typed: a text box; each send is ADDED to the answer
 *   "Your answer so far": the whole answer after every piece
 *   a follow-up (when the interviewer asks one): shown under the question
 *   with a "Follow-up" label; the first answer stays above, dimmed, and
 *   "Your answer so far" is the answer to the follow-up
 *   "Thinking…" while "next" is being judged; only End works then
 *   Redo, Hint (it says it lowers the score), Skip, Next ("Finish" on the
 *   last), End (asked first)
 * buttonsFor decides what may be pressed: e.g. Next is off while a press is
 * recorded or transcribed. A dropped connection says so and offers the
 * results; at the end the page moves on to "Scoring" by itself (onEnded).
 */

import { useEffect, useRef, useState } from 'react';
import LectureHeader from '../lecture/LectureHeader.jsx';
import HoldToTalk from './HoldToTalk.jsx';
import { HEADER, LAMP, STEPS, TEXT } from './interviewContent.js';
import { stepFor } from './interviewState.js';
import { buttonsFor, questionLabel, spaceStartsTalk, spaceStopsTalk } from './sessionState.js';
import useInterviewSession from './useInterviewSession.js';

const T = TEXT.session;

export default function SessionScreen({ interview, onEnded }) {
  const { state, talkStart, talkStop, sendText, command, connectionError } = useInterviewSession({
    interviewId: interview.id, input: interview.input, onEnded,
  });
  const [typed, setTyped] = useState('');
  const [asking, setAsking] = useState(false); // "End now?" is open
  const b = buttonsFor(state);

  // The space bar, from anywhere on the page (sessionState.spaceStartsTalk
  // decides: voice only, never from a text field). Read through a ref, so
  // the one listener always sees the latest state.
  const live = useRef({ state, talkStart, talkStop });
  useEffect(() => { live.current = { state, talkStart, talkStop }; });
  useEffect(() => {
    function onDown(e) {
      if (!spaceStartsTalk(e, live.current.state)) return;
      e.preventDefault(); // no page scroll
      live.current.talkStart();
    }
    function onUp(e) {
      if (!spaceStopsTalk(e, live.current.state)) return;
      e.preventDefault();
      live.current.talkStop();
    }
    window.addEventListener('keydown', onDown);
    window.addEventListener('keyup', onUp);
    return () => {
      window.removeEventListener('keydown', onDown);
      window.removeEventListener('keyup', onUp);
    };
  }, []);

  function send(e) {
    e.preventDefault();
    const text = typed.trim();
    if (!text || !b.type) return;
    sendText(text);
    setTyped('');
  }

  const label = questionLabel(state);
  const over = state.phase === 'ended' || state.phase === 'dropped';
  return (
    <>
      <LectureHeader text={HEADER} steps={STEPS} step={stepFor('live')} lamp={LAMP.live} />
      <div className="lc-body">
        <main className="lc-main iv-session">
          <p className="tk-mono lc-meta iv-phase" role="status">{T[state.phase]}</p>
          {label && <span className="tk-mono lc-label">{label}</span>}
          {state.question && <h1 className="tk-cd iv-question">{state.question}</h1>}
          {state.followUp && (
            <div className="iv-follow-up">
              <span className="tk-mono lc-label">{T.followUp}</span>
              <p className="tk-cd iv-follow-up-text">{state.followUp}</p>
            </div>
          )}
          {b.replay && (
            <button type="button" className="tk-mono tk-ghost lc-pill-sm iv-replay" onClick={() => command('repeat')}>
              {state.followUp ? T.replayFollowUp : T.replay}
            </button>
          )}
          {state.said && state.phase === 'speaking' && <p className="iv-said">{state.said}</p>}
          {state.hint && <p className="tk-mono lc-note iv-hint"><b>{T.hintGiven}:</b> {state.hint}</p>}

          {state.phase === 'dropped' && (
            <section className="lc-said" role="alert">
              <p>{T.dropped}</p>
              <button type="button" className="tk-mono tk-big lc-btn" onClick={onEnded}>{T.seeResults}</button>
            </section>
          )}
          {state.phase === 'ended' && <p className="iv-lede">{T.ended}</p>}

          {!over && interview.input === 'voice' && (
            <HoldToTalk enabled={b.talk} recording={state.phase === 'recording'} onStart={talkStart} onStop={talkStop} />
          )}
          {!over && interview.input === 'text' && (
            <form className="iv-type" onSubmit={send}>
              <label className="tk-mono lc-label" htmlFor="iv-typed">{T.typeLabel}</label>
              <textarea id="iv-typed" className="lc-input lc-textarea" rows={3} value={typed}
                onChange={(e) => setTyped(e.target.value)} />
              <button type="submit" className="tk-mono lc-btn" disabled={!b.type || !typed.trim()}>{T.add}</button>
            </form>
          )}

          {state.followUp && (
            <section className="iv-so-far iv-first-answer" aria-label={T.firstAnswer}>
              <span className="tk-mono lc-label">{T.firstAnswer}</span>
              <p>{state.firstAnswer}</p>
            </section>
          )}
          <section className="iv-so-far" aria-label={T.soFar}>
            <span className="tk-mono lc-label">{T.soFar}</span>
            <p aria-live="polite">{state.answer || <span className="lc-meta">{T.nothingYet}</span>}</p>
          </section>
          {state.note && <p className="lc-alert" role="alert">{state.note}</p>}
          {connectionError && state.phase === 'connecting' && <p className="lc-alert" role="alert">{connectionError}</p>}

          {!over && (
            <div className="lc-buttons lc-buttons-left iv-controls">
              <button type="button" className="tk-mono tk-ghost lc-btn" disabled={!b.redo} onClick={() => command('redo')}>{T.redo}</button>
              <button type="button" className="tk-mono tk-ghost lc-btn" disabled={!b.hint} onClick={() => command('hint')}
                aria-describedby="iv-hint-warn">{T.hint}</button>
              <button type="button" className="tk-mono tk-ghost lc-btn" disabled={!b.skip} onClick={() => command('skip')}>{T.skip}</button>
              <button type="button" className="tk-mono tk-big lc-btn iv-primary" disabled={!b.next} onClick={() => command('next')}>{b.nextLabel}</button>
              <span id="iv-hint-warn" className="tk-mono lc-meta iv-hint-warn">{T.hintWarn}</span>
            </div>
          )}
          {!over && (asking ? (
            <div role="alertdialog" aria-label={T.endConfirm} className="tk-mono lc-confirm">
              <span>{T.endConfirm}</span>
              <button type="button" className="tk-mono tk-pill lc-pill-sm" autoFocus onClick={() => setAsking(false)}>{T.keep}</button>
              <button type="button" className="tk-mono lc-pill-sm lc-pill-ink" disabled={!b.end}
                onClick={() => { setAsking(false); command('end'); }}>{T.end}</button>
            </div>
          ) : (
            <button type="button" className="tk-mono tk-ghost lc-btn iv-end-btn" disabled={!b.end} onClick={() => setAsking(true)}>{T.end}</button>
          ))}
        </main>
      </div>
    </>
  );
}
