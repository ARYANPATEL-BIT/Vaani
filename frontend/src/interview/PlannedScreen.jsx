/**
 * PlannedScreen -- an interview whose questions are ready (state planned).
 *   1. When the server could ground fewer questions than were asked for,
 *      its notice ("only 9 questions could be grounded") comes first.
 *   2. How many questions were planned, and how they will be answered
 *      (voice, click to talk; or typed). The questions themselves are NOT
 *      shown: seeing them before the interview would spoil it.
 *   3. Start: the live session (SessionScreen.jsx, via onStart). And "End
 *      and score", asked first inside the page: it moves the interview to
 *      scoring (POST .../end) and cannot be undone; onEnded reloads it.
 */

import { useEffect, useRef, useState } from 'react';
import LectureHeader from '../lecture/LectureHeader.jsx';
import { endInterview } from './interviewApi.js';
import { HEADER, LAMP, STEPS, TEXT } from './interviewContent.js';
import { plannedView, stepFor } from './interviewState.js';

const T = TEXT.planned;

export default function PlannedScreen({ interview, onStart, onEnded, loadError }) {
  const [asking, setAsking] = useState(false);
  const [ending, setEnding] = useState(false); // POST .../end is on its way
  const [error, setError] = useState(null);
  const endRef = useRef(null);
  const backToEnd = useRef(false); // the question closed: focus End again
  const view = plannedView(interview);

  // Keep, or an End the server refused, removes the buttons that had focus:
  // put it back on "End and score", so a keyboard user is not sent to the
  // top of the page. Set in the handlers, so a first render never moves it.
  useEffect(() => {
    if (!asking && backToEnd.current) {
      backToEnd.current = false;
      endRef.current?.focus();
    }
  }, [asking]);

  async function end() {
    // Disabled at once, so a double click sends ONE request (two used to
    // reach the server, and the second came back refused).
    setEnding(true);
    const res = await endInterview(interview.id);
    if (res.error) {
      setEnding(false);
      setError(res.error);
      backToEnd.current = true;
      setAsking(false);
    } else if (await onEnded() === undefined) {
      // Ended, but reading it back failed (loadError says why): free the
      // buttons rather than leave them disabled for good.
      setEnding(false);
    } // else it stays disabled: the next screen ("Scoring") replaces this one
  }

  function keep() {
    backToEnd.current = true;
    setAsking(false);
  }

  return (
    <>
      <LectureHeader text={HEADER} steps={STEPS} step={stepFor('planned')} lamp={LAMP.planned} />
      <div className="lc-body">
        <main className="lc-main">
          <span className="tk-mono lc-meta">{interview.lectures.map((l) => l.title).join(' · ')}</span>
          {view.notice && (
            <section className="lc-said iv-notice" role="status">
              <span className="tk-mono lc-said-label">{T.fewer}</span>
              <p>{view.notice}</p>
            </section>
          )}
          <div className="lc-title-row">
            <h1 className="tk-cd lc-h1 lc-h1-md">{T.title}<span className="tk-dot">.</span></h1>
          </div>
          <p className="tk-cd iv-count-line">
            {T.count(view.count)}
            {view.short && <span className="tk-mono lc-meta"> · {view.asked} asked for</span>}
          </p>
          <p className="iv-lede">{interview.input === 'text' ? T.howText : T.howVoice}</p>
          {(error || loadError) && <p className="lc-alert" role="alert">{error || loadError}</p>}
          <div className="lc-buttons lc-buttons-left iv-end">
            {asking ? (
              <div role="alertdialog" aria-label={T.confirm} className="tk-mono lc-confirm">
                <span>{T.confirm}</span>
                {/* Focus starts on Keep: Enter by mistake keeps the interview. */}
                <button type="button" className="tk-mono tk-pill lc-pill-sm" autoFocus disabled={ending} onClick={keep}>{T.keep}</button>
                <button type="button" className="tk-mono lc-pill-sm lc-pill-ink" disabled={ending} onClick={end}>{T.end}</button>
              </div>
            ) : (
              <>
                <button type="button" className="tk-mono tk-big lc-btn iv-primary iv-start" onClick={onStart}>{T.start}</button>
                <button ref={endRef} type="button" className="tk-mono tk-ghost lc-btn" onClick={() => { setError(null); setAsking(true); }}>{T.end}</button>
              </>
            )}
          </div>
        </main>
      </div>
    </>
  );
}
