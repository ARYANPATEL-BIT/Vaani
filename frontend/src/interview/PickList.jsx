/**
 * PickList -- the setup's first step: my lectures, one checkbox row each
 * (number, title, subject, date, how many concepts can be asked about).
 * A lecture that cannot be asked about is greyed out: its checkbox is
 * disabled and the row says why, in the server's words ("needs
 * re-analysis", "analysis failed", ...).
 *
 * Ticking a ninth lecture is refused by toggleLecture (setup.js); its short
 * message sits under the list in a polite live region (role="status"), so
 * a screen reader hears it once, after what it is saying.
 * When the list has lectures and NONE can be picked (noneSelectable,
 * setup.js), a box above it says so, why, and links to Observe: a list of
 * greyed-out rows alone did not tell the student what to do.
 * Topic names are not in GET /api/interviews/lectures, so the row shows
 * the number of concepts instead (asked of the backend, not built yet).
 */

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { OBSERVE_PATH } from '../config.js';
import { TEXT } from './interviewContent.js';
import { noneSelectable, toggleLecture } from './setup.js';

const T = TEXT.pick;

export default function PickList({ rows, selected, onSelected, limits, error, onNext }) {
  const [message, setMessage] = useState(null);

  function toggle(row) {
    const next = toggleLecture(selected, row, limits);
    onSelected(next.selected);
    setMessage(next.message);
  }

  return (
    <>
      <div className="lc-title-row">
        <h1 className="tk-cd lc-h1 lc-h1-md" tabIndex={-1}>{T.title}<span className="tk-dot">.</span></h1>
      </div>
      <p className="iv-lede">{T.lede}</p>
      {error && <p className="lc-alert" role="alert">{error}</p>}
      {rows === null && !error && <p className="tk-mono lc-lede">{TEXT.loading}</p>}
      {rows && rows.length === 0 && <p className="tk-mono lc-lede">{T.empty}</p>}
      {rows && noneSelectable(rows) && (
        <section className="lc-said iv-notice iv-none">
          <p>{T.noneSelectable}</p>
          <Link className="tk-mono tk-ghost lc-btn" to={OBSERVE_PATH}>{T.toObserve}</Link>
        </section>
      )}
      {rows && rows.length > 0 && (
        <fieldset className="iv-pick">
          <legend className="iv-sr">{T.title}</legend>
          <div className="tk-mono iv-pick-cols tk-wide-only" aria-hidden="true">
            <span />{T.cols.map((c) => <span key={c}>{c}</span>)}
          </div>
          {rows.map((r) => {
            const on = selected.includes(r.id);
            return (
              <label key={r.id} className={`iv-pick-row${r.selectable ? '' : ' iv-pick-off'}${on ? ' iv-pick-on' : ''}`}>
                <input type="checkbox" checked={on} disabled={!r.selectable} onChange={() => toggle(r)}
                  aria-describedby={r.selectable ? undefined : `why-${r.id}`} />
                <span className="tk-cd iv-pick-no">{r.no}</span>
                <span className="iv-pick-title">
                  <span className="tk-cd iv-pick-name">{r.title}</span>
                  <span className="tk-mono lc-meta">{r.subject}</span>
                </span>
                <span className="tk-mono lc-meta">{r.date}</span>
                {r.selectable
                  ? <span className="tk-mono lc-meta">{r.concepts}</span>
                  : <span id={`why-${r.id}`} className="tk-mono lc-chip lc-chip-unverified iv-why">{r.reason}</span>}
              </label>
            );
          })}
        </fieldset>
      )}
      <p className="tk-mono lc-err" role="status">{message}</p>
      <div className="lc-bar-row iv-bar">
        <span className="tk-mono lc-meta">{T.chosen(selected.length, limits.maxLectures)} · {T.foot}</span>
        <button type="button" className="tk-mono tk-big lc-btn" disabled={selected.length === 0} onClick={onNext}>{T.next}</button>
      </div>
    </>
  );
}
