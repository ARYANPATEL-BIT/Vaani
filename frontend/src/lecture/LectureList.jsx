/**
 * LectureList -- my lectures as a tape archive: one row per lecture with its
 * number, a cassette, the title, subject and audience, the scheduled time,
 * a status chip, Open and Delete. Delete asks inside the row first ("Delete
 * it? ... Keep / Delete"), because it removes the plan, transcript and report.
 *
 * While any lecture is processing, the list asks the server again every
 * LECTURE_POLL_MS, so its chip turns to Ready (or Failed) on its own.
 * Newest first, as the server sends them; the number counts up from the
 * oldest (001), so a lecture keeps its number when newer ones are added.
 */

import { useEffect, useState } from 'react';
import { LECTURE_POLL_MS } from '../config.js';
import cassetteUrl from '../assets/lecture/cassette.webp';
import reelUrl from '../assets/lecture/reel.webp';
import LectureHeader from './LectureHeader.jsx';
import { deleteLecture, listLectures } from './lectureApi.js';
import { LAMP, TEXT } from './lectureContent.js';
import { formatWhen } from './timeFormat.js';

const T = TEXT.list;
const TILTS = [-3, -1.5, 0, 1.5, 3]; // each cassette a little askew, as in the design

export function StatusChip({ status }) {
  return (
    <span className="lc-chip-wrap">
      {status === 'processing' && <img className="lc-chip-reel" src={reelUrl} alt="" />}
      <span className={`tk-mono lc-chip lc-chip-${status}`}>{TEXT.chip[status] ?? status}</span>
    </span>
  );
}

export default function LectureList({ onOpen, onNew }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState(null);
  const [asking, setAsking] = useState(null); // id of the row asking "delete it?"
  const [version, setVersion] = useState(0); // bump to load the list again

  useEffect(() => {
    let stop = false; // set when the page is left: a late answer is ignored
    let timer;
    async function load() {
      const res = await listLectures();
      if (stop) return;
      if (res.error) { setError(res.error); return; }
      setError(null);
      setItems(res.body);
      if (res.body.some((l) => l.status === 'processing')) timer = setTimeout(load, LECTURE_POLL_MS);
    }
    load();
    return () => { stop = true; clearTimeout(timer); };
  }, [version]);

  async function remove(id) {
    const res = await deleteLecture(id);
    setAsking(null);
    if (res.error) setError(res.error);
    else setVersion((v) => v + 1);
  }

  const list = items ?? [];
  return (
    <>
      <LectureHeader lamp={LAMP.list} />
      <div className="lc-body">
        <main className="lc-main lc-list-main">
          <div className="lc-title-row">
            <h1 className="tk-cd lc-h1">{T.title}<span className="tk-dot">.</span></h1>
            <button type="button" className="tk-mono tk-big lc-new" onClick={onNew}>{T.newButton}</button>
          </div>
          <p className="tk-mono lc-lede">{T.lede}</p>
          {error && <p className="lc-alert" role="alert">{error}</p>}
          <section aria-label={T.archive}>
            <div className="tk-mono lc-list-cols tk-wide-only" aria-hidden="true">
              {T.cols.map((c) => <span key={c}>{c}</span>)}<span />
            </div>
            {items && list.length === 0 && <p className="tk-mono lc-lede">{T.empty}</p>}
            <ol className="lc-tapes">
              {list.map((l, i) => {
                const no = String(list.length - i).padStart(3, '0');
                const confirm = asking === l.id;
                return (
                  // lc-rise: the rows rise in one after another, 70 ms apart (lectureMotion.css).
                  <li key={l.id} className={`lc-tape ix-row lc-rise${confirm ? ' lc-tape-asking' : ''}`}
                    style={{ animationDelay: `${i * 70}ms` }}>
                    <span className="tk-cd lc-tape-no">{no}</span>
                    <img className="lc-tape-cassette" src={cassetteUrl} alt=""
                      style={{ transform: `rotate(${TILTS[i % TILTS.length]}deg)` }} />
                    <div className="lc-tape-title">
                      <div className="tk-cd lc-tape-name">{l.title}</div>
                      <div className="tk-mono lc-meta">{l.subject} · {l.audience}</div>
                    </div>
                    <span className="tk-mono lc-meta lc-tape-when">{formatWhen(l.scheduled_start)}</span>
                    <StatusChip status={l.status} />
                    {confirm ? (
                      <div role="alertdialog" aria-label={`Delete ${l.title}?`} className="tk-mono lc-tape-actions lc-confirm">
                        <span>{T.confirm}</span>
                        {/* Focus starts on Keep: Enter by mistake keeps the tape. */}
                        <button type="button" className="tk-mono tk-pill lc-pill-sm" autoFocus onClick={() => setAsking(null)}>{T.keep}</button>
                        <button type="button" className="tk-mono lc-pill-sm lc-pill-ink" onClick={() => remove(l.id)}>{T.del}</button>
                      </div>
                    ) : (
                      <div className="lc-tape-actions">
                        <button type="button" className="tk-mono tk-pill lc-pill-sm" onClick={() => onOpen(l.id)}
                          aria-label={`Open ${l.title}`}>{T.open}</button>
                        <button type="button" className="tk-mono lc-text-btn" onClick={() => setAsking(l.id)}
                          aria-label={`Delete ${l.title}`}>{T.del}</button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ol>
          </section>
        </main>
      </div>
      <footer className="lc-foot lc-foot-split">
        <span className="tk-mono lc-meta">{T.footLeft(list.length)}</span>
        <span className="tk-mono lc-meta tk-wide-only">{T.footRight(LECTURE_POLL_MS / 1000)}</span>
      </footer>
    </>
  );
}
