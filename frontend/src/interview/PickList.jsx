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
 *
 * Once something is picked, Next lives in the clipboard panel
 * (ClipPanel.jsx); the bar here keeps the count and, with nothing picked,
 * the disabled Next. hotId: the lecture whose x on the clipboard is
 * hovered or focused; its row is outlined in red.
 */

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { OBSERVE_PATH } from '../config.js';
import { TEXT } from './interviewContent.js';
import { pickInputId } from './clipboard.js';
import { noneSelectable, toggleLecture } from './setup.js';

const T = TEXT.pick;

export default function PickList({ rows, selected, onSelected, limits, error, hotId }) {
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
              <label key={r.id} className={`iv-pick-row${r.selectable ? '' : ' iv-pick-off'}${on ? ' iv-pick-on' : ''}${hotId === r.id ? ' iv-pick-hot' : ''}`}>
                <input type="checkbox" id={pickInputId(r.id)} checked={on} disabled={!r.selectable} onChange={() => toggle(r)}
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
      {/* The limit message is about the full list: once one is removed (here
          or on the clipboard) it no longer applies. */}
      <p className="tk-mono lc-err" role="status">{selected.length >= limits.maxLectures ? message : null}</p>
      <div className="lc-bar-row iv-bar">
        <span className="tk-mono lc-meta">{T.chosen(selected.length, limits.maxLectures)} · {T.foot}</span>
        {selected.length === 0 && <button type="button" className="tk-mono tk-big lc-btn" disabled>{T.next}</button>}
      </div>
    </>
  );
}
