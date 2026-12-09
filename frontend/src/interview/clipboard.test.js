/* global process */
/**
 * clipboard.test.js -- the pick step's clipboard rules (clipboard.js) on the
 * REAL module. No browser, no React, no timers. Run with:
 *   node frontend/src/interview/clipboard.test.js
 *
 * Covers: pick order and the top card, the arrival queue (quick clicks
 * wait in turn, a card removed while waiting or arriving, re-ticking a
 * leaving card, reduced motion), coverage by subject, ticket spacing up to
 * eight picks, the live-region sentence and the focus after a remove.
 */

import { readFileSync } from 'node:fs';
import {
  announcement, clipVars, coverage, displayOrder, dropLeaving, EMPTY_QUEUE, focusAfterRemove,
  landCard, landedIds, launchNext, queueFrom, slotTop, syncQueue, ticketStep,
} from './clipboard.js';
import { TEXT } from './interviewContent.js';
import { PICKABLE } from './interviewFixtures.js';
import { pickerRows } from './setup.js';

let passed = 0;
let failed = 0;
function assert(description, condition) {
  if (condition) { passed += 1; console.log(`  ok   ${description}`); }
  else { failed += 1; console.log(`  FAIL ${description}`); }
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// config.js reads Vite's import.meta.env, so node cannot import it: read
// INTERVIEW_CLIP's object from its source, so the tests use the real sizes.
const configText = readFileSync(new URL('../config.js', import.meta.url), 'utf-8');
const clipBlock = configText.match(/export const INTERVIEW_CLIP = (\{[\s\S]*?\n\});/)[1];
const INTERVIEW_CLIP = new Function(`return ${clipBlock};`)();

// --- pick order, top card ---
assert('newest first: the last pick is the top card', same(displayOrder(['a', 'b', 'c']), ['c', 'b', 'a']));
assert('displayOrder does not change the board it is given', (() => { const b = ['a', 'b']; displayOrder(b); return same(b, ['a', 'b']); })());
assert('Back from settings: picks already made are on the board at once',
  same(queueFrom(['a', 'd']), { board: ['a', 'd'], waiting: [], arriving: null, leaving: [] }));

// --- the queue ---
let q = syncQueue(EMPTY_QUEUE, ['a']);
assert('a new pick waits for its turn', same(q.waiting, ['a']) && q.board.length === 0);
q = launchNext(q);
assert('launch: it is on the board and arriving', same(q.board, ['a']) && q.arriving === 'a' && q.waiting.length === 0);
assert('an arriving card is not counted yet', landedIds(q).length === 0);
q = landCard(q, 'a');
assert('landed: counted', same(landedIds(q), ['a']) && q.arriving === null);

// three quick clicks
q = syncQueue(q, ['a', 'b']);
q = syncQueue(q, ['a', 'b', 'c']);
q = syncQueue(q, ['a', 'b', 'c', 'd']);
assert('quick clicks queue in click order', same(q.waiting, ['b', 'c', 'd']));
q = launchNext(q);
assert('one card at a time', q.arriving === 'b' && same(q.waiting, ['c', 'd']));
q = launchNext(q);
assert('the next launch makes the previous card landed', q.arriving === 'c' && same(landedIds(q), ['a', 'b']));
assert('a late land timer for an earlier card changes nothing', landCard(q, 'b') === q);
assert('launch with nothing waiting changes nothing', launchNext(launchNext(q)).waiting.length === 0);

// remove while waiting, while arriving, from the board
let r = syncQueue(q, ['a', 'b', 'c']);
assert('a waiting pick that is unticked just stops waiting', same(r.waiting, []) && r.leaving.length === 0);
r = syncQueue(q, ['a', 'b', 'd']);
assert('an arriving card that is unticked leaves, and nothing is arriving',
  r.arriving === null && r.leaving.length === 1 && r.leaving[0].id === 'c');
r = syncQueue(q, ['b', 'c', 'd']);
const gone = r.leaving.find((l) => l.id === 'a');
assert('a board card leaves from its own slot (newest first: a was third of three)',
  gone && gone.slot === 2 && gone.count === 3 && same(r.board, ['b', 'c']));
r = dropLeaving(r, 'a');
assert('dropLeaving forgets it', r.leaving.length === 0);
r = syncQueue(syncQueue(q, ['b', 'c', 'd']), ['b', 'c', 'd', 'a']);
assert('re-ticked while leaving: it stops leaving and waits as a new pick',
  !r.leaving.some((l) => l.id === 'a') && same(r.waiting, ['d', 'a']));

// reduced motion
const instant = syncQueue(syncQueue(EMPTY_QUEUE, ['a', 'b'], { instant: true }), ['b', 'c'], { instant: true });
assert('reduced motion: on the board at once, no waiting, nothing arriving or leaving',
  same(instant, { board: ['b', 'c'], waiting: [], arriving: null, leaving: [] }));

// --- coverage ---
const rows = pickerRows([
  ...PICKABLE,
  { id: 'e', title: 'Friction', subject: 'Physics', created_at: '2026-11-01T10:00:00Z', selectable: true, reason: null, taught_concepts: 2 },
]);
const cov = coverage(rows, ['a', 'd', 'e']);
assert('concepts are summed', cov.concepts === 10);
assert('one entry per subject, in first-seen order, with its total',
  same(cov.subjects, [{ name: 'Physics', concepts: 9 }, { name: 'Maths', concepts: 1 }]));
assert('nothing landed: no coverage', same(coverage(rows, []), { concepts: 0, subjects: [] }));
assert('an id that is no longer a row is skipped', coverage(rows, ['zz', 'd']).concepts === 1);

// --- ticket spacing ---
const C = INTERVIEW_CLIP;
const full = C.ticketPx + C.ticketGapPx;
assert('a few tickets: full spacing, no overlap', ticketStep(3, C) === full);
assert('the top card sits at cardTopPx', slotTop(0, 1, C) === C.cardTopPx);
assert('the first ticket sits under the card', slotTop(1, 2, C) === C.cardTopPx + C.cardPx + C.gapPx);
for (let n = 1; n <= 8; n += 1) {
  const bottom = slotTop(n - 1, n, C) + (n === 1 ? C.cardPx : C.ticketPx);
  assert(`${n} picks fit on the board (bottom ${bottom} <= ${C.boardPx - C.boardPadPx})`, bottom <= C.boardPx - C.boardPadPx);
}
assert('eight picks: tickets overlap but each shows at least ticketShowPx',
  ticketStep(8, C) < C.ticketPx && ticketStep(8, C) >= C.ticketShowPx);
assert('very many picks: never less than ticketShowPx', ticketStep(40, C) === C.ticketShowPx);

// --- live region, focus ---
const title = (id) => rows.find((x) => x.id === id).title;
assert('added', announcement(['a'], ['a', 'd'], title, TEXT.clip) === 'One idea added');
assert('removed', announcement(['a', 'd'], ['d'], title, TEXT.clip) === "Newton's laws removed");
assert('no change: nothing said', announcement(['a'], ['a'], title, TEXT.clip) === null);
assert('focus after remove: the one below', focusAfterRemove(['c', 'b', 'a'], 'b') === 'a');
assert('the last one: the one above', focusAfterRemove(['c', 'b', 'a'], 'a') === 'b');
assert('the only one: null (focus goes back to the list)', focusAfterRemove(['a'], 'a') === null);

// --- css variables ---
const vars = clipVars(C);
assert('sizes and times reach the CSS from config', vars['--clip-panel'] === `${C.panelPx}px` && vars['--clip-lift-ms'] === `${C.liftMs}ms`);

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
