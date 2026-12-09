/**
 * ClipBoard -- the clipboard itself: the dark board, the clip, and one
 * paper slip per picked lecture. Three layers, bottom to top (the order
 * matters, clipboard.css gives each its z-index):
 *   1. the red base plate (ClipPlate), riveted to the board
 *   2. the paper: the newest pick as the big top card, older picks as
 *      tickets under it, newest first
 *   3. the steel wire, top roll and thumb tab (ClipWire), over the paper
 *
 * A slip is ONE element for its whole life: when a newer pick arrives, the
 * old top card is not swapped for a ticket, it changes class (is-top ->
 * is-ticket), and CSS transitions fold its height and move it down. Both
 * faces (card and ticket) are inside it; CSS shows one.
 *
 * Screen readers get an <ol> of the picks (newest first): each item has one
 * hidden sentence (number, title, subject, date, concepts) and a real
 * <button> "Remove <title>". The faces and the clip are aria-hidden.
 * Slips that are sliding out after a remove are drawn in a second layer
 * that is aria-hidden and inert: they are gone from the list already.
 */

import { ClipPlate, ClipWire } from './ClipArt.jsx';
import { displayOrder, removeButtonId, slotTop } from './clipboard.js';
import { TEXT } from './interviewContent.js';

const T = TEXT.clip;

function Slip({ row, top, slot, tilt, arriving, hot, leaving, onRemove, onHot }) {
  const isTop = slot === 0;
  const cls = ['iv-slip', isTop ? 'is-top' : 'is-ticket'];
  if (arriving) cls.push('is-arriving');
  if (hot) cls.push('is-hot');
  if (leaving) cls.push('is-leaving');
  const Tag = leaving ? 'div' : 'li';
  // The top card stands above every ticket (a new card slides over the old
  // one as it folds); a lower ticket stands above the one over it, so when
  // they overlap each one still shows its top edge (number and name).
  const style = { top: `${top}px`, zIndex: isTop ? 50 : slot, '--slip-tilt': `${isTop ? 0 : tilt}` };
  return (
    <Tag className={cls.join(' ')} style={style}>
      <span className="iv-sr">{`${row.no}. ${row.title}, ${row.subject}, ${row.date}, ${T.concepts(row.count)}`}</span>
      <span className="iv-slip-card" aria-hidden="true">
        <span className="tk-cd iv-slip-title">{row.title}</span>
        <span className="tk-cd iv-slip-q">?</span>
        <span className="tk-mono iv-slip-meta">{row.no} · {row.subject} · {row.date}</span>
        <span className="iv-slip-rule" />
        <span className="tk-mono iv-slip-ask">{T.toAsk(row.count)}</span>
      </span>
      <span className="iv-slip-ticket" aria-hidden="true">
        <span className="tk-cd iv-slip-no">{row.no}</span>
        <span className="iv-slip-name">
          <span className="tk-cd iv-slip-name-t">{row.title}</span>
          <span className="tk-mono iv-slip-k">{T.concepts(row.count)}</span>
        </span>
      </span>
      <button type="button" className="tk-mono iv-slip-x" id={leaving ? undefined : removeButtonId(row.id)}
        aria-label={T.remove(row.title)} onClick={() => onRemove(row.id)}
        onMouseEnter={() => onHot(row.id)} onMouseLeave={() => onHot(null)}
        // Keyboard focus lights it, as hovering does; focus that follows a
        // mouse click (moved here after a remove) does not: the browser's
        // own :focus-visible tells the two apart.
        onFocus={(e) => { if (e.target.matches(':focus-visible')) onHot(row.id); }} onBlur={() => onHot(null)}>
        <span aria-hidden="true">×</span>
      </button>
    </Tag>
  );
}

export default function ClipBoard({ rows, q, wireUp, clip, hotId, onRemove, onHot }) {
  const byId = (id) => rows.find((r) => r.id === id);
  const order = displayOrder(q.board);
  // Each ticket leans the same way for its whole life: by its place in
  // pick order, not on the board (which changes with every new pick).
  const tilt = (id) => (q.board.indexOf(id) % 2 === 0 ? -1 : 1) * clip.tiltDeg;

  return (
    // busy: a card is arriving; the old top card waits for the wire to
    // lift before it folds (clipboard.css), so the steps read in order.
    <div className={`iv-board${q.arriving === null ? '' : ' is-busy'}`}>
      <ClipPlate />
      <ol className="iv-slips" aria-label={T.list}>
        {order.map((id, slot) => {
          const row = byId(id);
          if (!row) return null;
          return (
            <Slip key={id} row={row} slot={slot} top={slotTop(slot, order.length, clip)} tilt={tilt(id)}
              arriving={id === q.arriving} hot={id === hotId} onRemove={onRemove} onHot={onHot} />
          );
        })}
      </ol>
      <div className="iv-slips" aria-hidden="true" inert>
        {q.leaving.map((l) => {
          const row = byId(l.id);
          if (!row) return null;
          return (
            <Slip key={l.id} row={row} slot={l.slot} top={slotTop(l.slot, l.count, clip)} tilt={0}
              leaving onRemove={onRemove} onHot={onHot} />
          );
        })}
      </div>
      <ClipWire up={wireUp} />
    </div>
  );
}
