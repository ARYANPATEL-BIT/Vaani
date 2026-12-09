/**
 * useClipQueue -- runs the clipboard's queue (clipboard.js) on a clock.
 * The only file of the clipboard with timers; the rules stay pure.
 *
 * selected   the list's ticked ids, in tick order (the truth)
 * clip       INTERVIEW_CLIP (config.js): the times
 * reduced    the visitor asked for less motion: no queue, no timers;
 *            every card is in its final place at once
 *
 * Returns { q, wireUp }: the queue (board, waiting, arriving, leaving) and
 * whether the steel wire is raised.
 *
 * One card's arrival, from the moment it is launched:
 *   0                      the wire starts to lift (liftMs)
 *   liftMs                 the card starts to slide in (slideMs)
 *   liftMs + slideMs       the wire drops onto it (dropMs)
 *   + dropMs               the card has landed: the coverage counts it
 * Quick clicks: the next launch waits until cardGapMs after the last one.
 * A new launch replaces the arriving card's timers, so the wire stays up
 * through a run of quick clicks and drops once, after the last card.
 */

import { useEffect, useRef, useState } from 'react';
import { dropLeaving, landCard, launchNext, queueFrom, syncQueue } from './clipboard.js';

export default function useClipQueue(selected, clip, reduced) {
  // Opened with picks already made (Back from settings): all on the board.
  const [q, setQ] = useState(() => queueFrom(selected));
  const [seen, setSeen] = useState(selected);
  const [wireRaised, setWireRaised] = useState(false);
  // When the last launch happened (performance.now() ms). A ref, not state:
  // reading it must not re-render anything.
  const lastLaunch = useRef(-Infinity);

  // Follow `selected` during render (React's "adjust state when a prop
  // changes" pattern), so the waiting card exists in the same render as the
  // tick, with no extra frame in between.
  if (seen !== selected) {
    setSeen(selected);
    setQ((prev) => syncQueue(prev, selected, { instant: reduced }));
  }

  // Launch the first waiting card when its turn comes.
  const next = q.waiting[0];
  useEffect(() => {
    if (next === undefined) return undefined;
    const wait = Math.max(0, lastLaunch.current + clip.cardGapMs - performance.now());
    const timer = setTimeout(() => {
      lastLaunch.current = performance.now();
      setQ(launchNext);
      setWireRaised(true);
    }, wait);
    // The waiting list changed before the turn came (another tick, an
    // untick): forget this timer; the effect runs again with the new first.
    return () => clearTimeout(timer);
  }, [next, clip.cardGapMs]);

  // The arriving card: drop the wire after the slide, then count it landed.
  // When another card is launched first, or this one is unticked, the
  // cleanup cancels both timers: the newer card's timers take over.
  const { arriving } = q;
  useEffect(() => {
    if (arriving === null) return undefined;
    const slideEnd = clip.liftMs + clip.slideMs;
    const drop = setTimeout(() => setWireRaised(false), slideEnd);
    const land = setTimeout(() => setQ((prev) => landCard(prev, arriving)), slideEnd + clip.dropMs);
    return () => { clearTimeout(drop); clearTimeout(land); };
  }, [arriving, clip.liftMs, clip.slideMs, clip.dropMs]);

  // Forget the cards that have finished sliding out. Another remove during
  // the wait restarts it; the earlier ones are already invisible by then.
  const { leaving } = q;
  useEffect(() => {
    if (leaving.length === 0) return undefined;
    const ids = leaving.map((l) => l.id);
    const timer = setTimeout(() => setQ((prev) => ids.reduce(dropLeaving, prev)), clip.removeMs);
    return () => clearTimeout(timer);
  }, [leaving, clip.removeMs]);

  // The wire is up only while a card is arriving: if the arriving card is
  // unticked mid-slide, the wire comes down with it.
  return { q, wireUp: wireRaised && arriving !== null && !reduced };
}
