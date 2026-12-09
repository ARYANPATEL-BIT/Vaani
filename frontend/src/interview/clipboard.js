/**
 * clipboard.js -- the pick step's clipboard, as pure functions (no React,
 * no timers, no config.js), so node tests them (clipboard.test.js).
 * useClipQueue.js runs the queue on a clock; ClipBoard.jsx and
 * ClipPanel.jsx draw what these return. The sizes come in as an argument
 * (INTERVIEW_CLIP from config.js, through the caller).
 *
 * THE QUEUE. The list's `selected` (ids in the order they were ticked) is
 * the truth. The clipboard follows it with a delay, one card at a time:
 *   waiting   ticked, but its card has not started to arrive yet
 *   board     on the clipboard, oldest first; the last one is the top card
 *   arriving  the id on the board whose card is still sliding in (or null)
 *   leaving   cards that were unticked and are sliding out: { id, slot, count }
 *             (slot and count: where it was, so it leaves from there)
 *
 *   syncQueue    follow a new `selected`: new ids wait, gone ids leave
 *   launchNext   the first waiting card starts to arrive
 *   landCard     its card has landed (the coverage counts it from now on)
 *   dropLeaving  a leaving card has finished leaving
 *
 * THE LAYOUT. displayOrder (newest first), ticketStep and slotTop place the
 * top card and the tickets on the board's fixed height; past what fits, the
 * tickets overlap (each shows at least ticketShowPx).
 */

export const EMPTY_QUEUE = { board: [], waiting: [], arriving: null, leaving: [] };

/** The queue for a page that opens with picks already made (Back from the
 *  settings): everything is on the board at once, nothing arrives. */
export function queueFrom(selected) {
  return { ...EMPTY_QUEUE, board: [...selected] };
}

/**
 * Follow a new `selected`. Ids not in the queue yet wait at the end; ids
 * no longer selected leave the board (from their slot) or simply stop
 * waiting. instant (reduced motion): every waiting card goes straight onto
 * the board, and nothing leaves slowly.
 */
export function syncQueue(q, selected, { instant = false } = {}) {
  const keep = (id) => selected.includes(id);
  const known = [...q.board, ...q.waiting];
  const shown = displayOrder(q.board);
  const gone = q.board.filter((id) => !keep(id));
  const leaving = instant ? [] : [
    ...q.leaving.filter((l) => !selected.includes(l.id)), // re-ticked while leaving: back as new
    ...gone.map((id) => ({ id, slot: shown.indexOf(id), count: q.board.length })),
  ];
  const board = q.board.filter(keep);
  const waiting = [...q.waiting.filter(keep), ...selected.filter((id) => !known.includes(id))];
  const arriving = keep(q.arriving) ? q.arriving : null;
  if (instant) return { board: [...board, ...waiting], waiting: [], arriving: null, leaving };
  return { board, waiting, arriving, leaving };
}

/** The first waiting card starts to arrive: it becomes the top card. */
export function launchNext(q) {
  if (q.waiting.length === 0) return q;
  const [id, ...rest] = q.waiting;
  return { ...q, board: [...q.board, id], waiting: rest, arriving: id };
}

/** The card `id` has landed. A later card may already be arriving: then
 *  nothing changes (that one lands on its own timer). */
export function landCard(q, id) {
  return q.arriving === id ? { ...q, arriving: null } : q;
}

export function dropLeaving(q, id) {
  return { ...q, leaving: q.leaving.filter((l) => l.id !== id) };
}

/** Newest first: index 0 is the top card, then the tickets. */
export function displayOrder(board) {
  return [...board].reverse();
}

/** The cards that have landed, in pick order (what the coverage counts). */
export function landedIds(q) {
  return q.board.filter((id) => id !== q.arriving);
}

/**
 * Coverage of the given lectures: total concepts, and one entry per subject
 * (in the order the subjects first appear) with its concept total.
 * rows: pickerRows(...) (setup.js), each with subject and count.
 */
export function coverage(rows, ids) {
  const subjects = [];
  let concepts = 0;
  for (const id of ids) {
    const row = rows.find((r) => r.id === id);
    if (!row) continue;
    concepts += row.count;
    const s = subjects.find((x) => x.name === row.subject);
    if (s) s.concepts += row.count;
    else subjects.push({ name: row.subject, concepts: row.count });
  }
  return { concepts, subjects };
}

/** The distance from one ticket's top edge to the next one's, for a board
 *  holding `count` slips (the top card plus count - 1 tickets). */
export function ticketStep(count, clip) {
  const tickets = count - 1;
  const full = clip.ticketPx + clip.ticketGapPx;
  if (tickets <= 1) return full;
  const room = clip.boardPx - clip.cardTopPx - clip.cardPx - clip.gapPx - clip.boardPadPx;
  const fit = (room - clip.ticketPx) / (tickets - 1);
  return Math.max(clip.ticketShowPx, Math.min(full, fit));
}

/** The top edge, in px from the board's top, of the slip at `slot`
 *  (0 = the top card) on a board holding `count` slips. */
export function slotTop(slot, count, clip) {
  if (slot === 0) return clip.cardTopPx;
  return clip.cardTopPx + clip.cardPx + clip.gapPx + (slot - 1) * ticketStep(count, clip);
}

/** What the live region says after `prev` became `next` (lists of ids):
 *  "<title> added" or "<title> removed", or null when nothing changed. */
export function announcement(prev, next, titleOf, words) {
  const added = next.find((id) => !prev.includes(id));
  if (added !== undefined) return words.added(titleOf(added));
  const removed = prev.find((id) => !next.includes(id));
  if (removed !== undefined) return words.removed(titleOf(removed));
  return null;
}

/** After removing `id` from the clipboard, the pick whose x gets the focus:
 *  the one below it, else the one above, else null (nothing left: the
 *  caller puts focus back on the list). order: displayOrder(...). */
export function focusAfterRemove(order, id) {
  const i = order.indexOf(id);
  if (i === -1) return null;
  return order[i + 1] ?? order[i - 1] ?? null;
}

/** The element ids focus moves to after a remove: a slip's x button, or a
 *  row's checkbox in the list (PickList.jsx). */
export const removeButtonId = (id) => `iv-x-${id}`;
export const pickInputId = (id) => `iv-pick-${id}`;

/** INTERVIEW_CLIP as CSS custom properties, for the panel's style. */
export function clipVars(clip) {
  const px = (n) => `${n}px`;
  const ms = (n) => `${n}ms`;
  return {
    '--clip-panel': px(clip.panelPx),
    '--clip-panel-narrow': px(clip.panelNarrowPx),
    '--clip-board': px(clip.boardPx),
    '--clip-card': px(clip.cardPx),
    '--clip-ticket': px(clip.ticketPx),
    '--clip-tilt': `${clip.tiltDeg}deg`,
    '--clip-panel-ms': ms(clip.panelMs),
    '--clip-lift-ms': ms(clip.liftMs),
    '--clip-slide-ms': ms(clip.slideMs),
    '--clip-drop-ms': ms(clip.dropMs),
    '--clip-fold-ms': ms(clip.foldMs),
    '--clip-remove-ms': ms(clip.removeMs),
  };
}
