/**
 * ClipPanel -- the right panel of the pick step: the running order as a
 * clipboard (docs/design/interview-clipboard/README.md). Top to bottom:
 *   "Running order · N of M picked" and "N lectures clipped."
 *   the clipboard (ClipBoard.jsx)
 *   coverage: "X concepts · Y subjects", one chip per subject
 *   Next
 * N counts the click at once; the coverage counts a card when it has
 * landed (useClipQueue.js). M: lectures that can be picked.
 *
 * With nothing picked the panel is closed: no width, hidden and inert
 * (nothing in it can be reached or read). Its width animates, so the list
 * beside it narrows and widens smoothly (clipboard.css).
 *
 * Phone (clipboard.css, under 768 px): the panel is a bottom tray. Its bar
 * (a button: the small clip, the newest title, "N picked") opens the full
 * panel over the page; Escape or the bar closes it. Next is always shown.
 *
 * The list's checkboxes stay the real controls: x on a slip unticks the
 * same lecture through onRemove. Then focus moves to the next slip's x,
 * or back to the lecture's checkbox when nothing is left.
 * The live region (outside the panel, so it still speaks when the panel
 * closes) says "<title> added" / "<title> removed".
 */

import { useEffect, useId, useRef, useState } from 'react';
import { INTERVIEW_CLIP } from '../config.js';
import ClipBoard from './ClipBoard.jsx';
import { ClipMini } from './ClipArt.jsx';
import {
  announcement, clipVars, coverage, displayOrder, focusAfterRemove, landedIds, pickInputId, removeButtonId,
} from './clipboard.js';
import { TEXT } from './interviewContent.js';
import useClipQueue from './useClipQueue.js';

const T = TEXT.clip;
const VARS = clipVars(INTERVIEW_CLIP);

export default function ClipPanel({ rows, selected, reduced, hotId, onHot, onRemove, onNext }) {
  const { q, wireUp } = useClipQueue(selected, INTERVIEW_CLIP, reduced);
  const [trayOpen, setTrayOpen] = useState(false);
  const [said, setSaid] = useState('');
  const [heard, setHeard] = useState(selected);
  const focusTo = useRef(null); // the element id to focus after the next change
  const barRef = useRef(null);
  const headId = useId();
  const bodyId = useId();

  const titleOf = (id) => rows.find((r) => r.id === id)?.title ?? '';
  // The live region follows `selected` during render, like the queue does.
  if (heard !== selected) {
    setHeard(selected);
    setSaid(announcement(heard, selected, titleOf, T) ?? '');
  }

  useEffect(() => {
    const id = focusTo.current;
    if (!id) return;
    focusTo.current = null;
    document.getElementById(id)?.focus();
  }, [selected]);

  function remove(id) {
    const next = focusAfterRemove(displayOrder(q.board), id);
    focusTo.current = next === null ? pickInputId(id) : removeButtonId(next);
    onHot(null); // the slip under the pointer is going away
    onRemove(id);
  }

  const n = selected.length;
  const open = n > 0;
  const tray = trayOpen && open; // the tray shuts with the panel
  const pickable = rows.filter((r) => r.selectable).length;
  const cov = coverage(rows, landedIds(q));
  const newest = rows.find((r) => r.id === selected[n - 1]);

  function closeTray(event) {
    if (event.key !== 'Escape' || !tray) return;
    setTrayOpen(false);
    barRef.current?.focus();
  }

  const cls = ['iv-clip'];
  if (open) cls.push('is-open');
  if (tray) cls.push('is-tray');
  if (reduced) cls.push('is-still');

  return (
    <>
      <aside className={cls.join(' ')} style={VARS} aria-labelledby={headId} inert={!open} onKeyDown={closeTray}>
        <div className="iv-clip-inner">
          <button type="button" ref={barRef} className="iv-tray-bar" aria-expanded={tray} aria-controls={bodyId}
            onClick={() => setTrayOpen((o) => !o)}>
            <ClipMini />
            <span className="iv-sr">{T.open}: </span>
            <span className="tk-cd iv-tray-title">{newest?.title}</span>
            <span className="tk-mono iv-tray-count">{T.picked(n)}</span>
          </button>
          <div className="iv-clip-body" id={bodyId}>
            <p className="tk-mono iv-clip-label">{T.label(n, pickable)}</p>
            <h2 className="tk-cd iv-clip-head" id={headId}>{T.heading(n)}</h2>
            <ClipBoard rows={rows} q={q} wireUp={wireUp} clip={INTERVIEW_CLIP}
              hotId={hotId} onRemove={remove} onHot={onHot} />
            <div className="iv-cov">
              {cov.subjects.length > 0 && (
                <>
                  <p className="tk-mono iv-cov-line">{T.coverage(cov.concepts, cov.subjects.length)}</p>
                  <ul className="iv-cov-chips">
                    {cov.subjects.map((s) => (
                      <li key={s.name} className="tk-mono lc-chip">{s.name} {s.concepts}</li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          </div>
          <button type="button" className="tk-mono tk-big lc-btn iv-clip-next" onClick={onNext}>{TEXT.pick.next}</button>
        </div>
      </aside>
      <p className="iv-sr" role="status">{said}</p>
    </>
  );
}
