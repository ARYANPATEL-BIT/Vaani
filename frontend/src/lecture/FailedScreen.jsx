/**
 * FailedScreen -- a lecture whose processing failed: "Failed." struck
 * through, the deck stopped with a snapped tape, and one plain sentence.
 * The server's error text (GET /api/lectures/{id} `error`) is never shown:
 * it goes to console.debug (plainError.js). A failed lecture cannot be
 * restarted, so the way on is back, delete (asked first, inside the page)
 * or a new lecture.
 */

import { useEffect, useState } from 'react';
import { logRaw } from '../api/plainError.js';
import Deck from './Deck.jsx';
import LectureHeader from './LectureHeader.jsx';
import PlanAside from './PlanAside.jsx';
import { deleteLecture } from './lectureApi.js';
import { LAMP, TEXT } from './lectureContent.js';

const T = TEXT.failed;

export default function FailedScreen({ lecture, onBack, onNew }) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => logRaw(`lecture ${lecture.id} failed`, lecture.error), [lecture.id, lecture.error]);

  async function remove() {
    const res = await deleteLecture(lecture.id);
    if (res.error) { setError(res.error); setAsking(false); }
    else onBack();
  }

  return (
    <>
      <LectureHeader step={2} lamp={LAMP.offAir} />
      <div className="lc-body">
        <main className="lc-main">
          <div className="lc-stage-row">
            <div className="lc-struck">
              <h1 className="tk-cd lc-h1">{T.title}<span className="tk-dot">.</span></h1>
              <span className="lc-strike" aria-hidden="true" />
            </div>
            <Deck state="failed" counter="--- ---" label="Tape deck, stopped, the tape snapped" className="lc-deck-failed-size" />
          </div>
          <section className="lc-said" role="alert">
            <span className="tk-mono lc-said-label">{T.said}</span>
            <p>{T.message}</p>
          </section>
          <p className="tk-mono lc-meta">{T.explain}</p>
          {error && <p className="lc-alert" role="alert">{error}</p>}
          <div className="lc-buttons lc-buttons-left">
            <button type="button" className="tk-mono tk-ghost lc-btn" onClick={onBack}>{T.back}</button>
            {asking ? (
              <div role="alertdialog" aria-label={TEXT.list.confirm} className="tk-mono lc-confirm">
                <span>{TEXT.list.confirm}</span>
                <button type="button" className="tk-mono tk-pill lc-pill-sm" autoFocus onClick={() => setAsking(false)}>{TEXT.list.keep}</button>
                <button type="button" className="tk-mono lc-pill-sm lc-pill-ink" onClick={remove}>{TEXT.list.del}</button>
              </div>
            ) : (
              <button type="button" className="tk-mono tk-big lc-btn" onClick={() => setAsking(true)}>{T.del}</button>
            )}
            <button type="button" className="tk-mono tk-ghost lc-btn" onClick={onNew}>{T.newOne}</button>
          </div>
        </main>
        <PlanAside topics={lecture.topics} note={TEXT.aside.failed} />
      </div>
    </>
  );
}
